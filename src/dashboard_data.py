"""Read and verify the compact data served by the local dashboard."""

import argparse
import hashlib
import json
import sys
from datetime import UTC, datetime

import psycopg
import streamlit as st

from .analysis import REPORT_DIR, execute_report
from .business_validation import validate
from .config import CPIH, POSTCODES
from .database import ROOT, ConfigurationError, connect_dashboard, verify_target
from .historical import OUTPUT, PLAN, selected_inputs, write_json

REPORTS = ("national", "region", "country_type", "postcode", "quality",
           "country_type_growth", "check_national", "check_median")
PROFILE = OUTPUT / "profile.json"
AUDIT = OUTPUT / "analytics_audit.json"
RELEASE = REPORT_DIR / "dashboard_release.json"
POPULATIONS = {"A": "Category A", "ALL": "Categories A and B"}
LOW_VOLUME = 30


class DashboardDataError(Exception):
    """Signal that the approved analytical data cannot be served."""


def digest(content):
    """Return a SHA-256 fingerprint for data or metadata bytes."""
    return hashlib.sha256(content).hexdigest()


def read_live():
    """Read snapshot identity and the national cache in one read-only transaction."""
    try:
        with connect_dashboard() as connection:
            connection.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            connection.execute("SELECT set_config('statement_timeout', %s, TRUE)", ("5s",))
            verify_target(connection)
            snapshots = connection.execute("""
                SELECT p.sale_year, p.slot, s.source_key, s.sha256
                FROM analytics.approved_property_snapshot p
                JOIN core.source_file s USING (source_file_id)
                ORDER BY p.sale_year, p.slot
            """).fetchall()
            reference = connection.execute("""
                SELECT g.source_key, g.sha256, g.release_label,
                       c.source_key, c.sha256, c.release_label,
                       r.reference_month::text, i.index_value::text
                FROM analytics.reference_release r
                JOIN core.source_file g ON g.source_file_id = r.geography_source_file_id
                JOIN core.source_file c ON c.source_file_id = r.cpih_source_file_id
                JOIN core.dim_inflation i
                  ON (i.source_file_id, i.month_start) = (c.source_file_id, r.reference_month)
            """).fetchone()
            national = execute_report(connection, "national")["rows"]
    except ConfigurationError as error:
        raise DashboardDataError(f"Dashboard database configuration: {error}") from error
    except (psycopg.errors.UndefinedTable, psycopg.errors.UndefinedFunction,
            psycopg.errors.InvalidSchemaName) as error:
        raise DashboardDataError(
            "The local database is missing its analytical release. "
            "Restore the matching team database backup. See docs/team_setup.md."
        ) from error
    except (psycopg.Error, OSError) as error:
        raise DashboardDataError("Could not read the local analytical database. Check PostgreSQL and the local configuration for dashboard_reader.") from error
    if not snapshots or not reference or not national:
        raise DashboardDataError("The database is missing its analytical release or national cache.")
    return {"snapshots": snapshots, "reference": reference, "national": national}


def live_signature(live):
    """Fingerprint the selected input identities and every served national value."""
    return digest(json.dumps(live, sort_keys=True).encode())


def read_json(path):
    """Load one existing local evidence file."""
    return json.loads(path.read_bytes())


def evidence_paths():
    """List the exact evidence files used by the dashboard release."""
    return {**{name: REPORT_DIR / f"{name}.json" for name in REPORTS},
            "profile": PROFILE, "audit": AUDIT}


def publish_existing():
    """Register the existing verified exports against their historical source plan."""
    live = read_live()
    sources, manifest = selected_inputs(read_json(PLAN))
    expected = sorted(
        (int(source.release), 1 if source.path.endswith("-part1.csv")
         else 2 if source.path.endswith("-part2.csv") else 0,
         source.path, manifest[source.path]["sha256"])
        for source in sources
    )
    reference = live["reference"]
    if live["snapshots"] != expected or (
        reference[:2] != (POSTCODES.path, manifest[POSTCODES.path]["sha256"])
        or reference[3:5] != (CPIH.path, manifest[CPIH.path]["sha256"])
    ):
        raise DashboardDataError("The live source selection differs from the historical inputs.")
    payloads = {name: path.read_bytes() for name, path in evidence_paths().items()}
    evidence = {name: json.loads(content) for name, content in payloads.items()}
    reports = {name: evidence[name]["rows"] for name in REPORTS}
    differences = validate(reports, evidence["profile"])
    if live["national"] != reports["national"] or differences:
        raise DashboardDataError(f"National cache or business validation mismatch. {differences}")
    coverage = evidence["audit"]["coverage"]["rows"]
    if (len(coverage) != 1 or coverage[0][1] != sum(
        row["transaction_count"] for row in reports["national"] if row["population"] == "ALL"
    ) or coverage[0][4] != reference[-1]):
        raise DashboardDataError("The coverage audit differs from the national cache or CPIH reference.")
    write_json(RELEASE, {
        "signature": live_signature(live),
        "published_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "files": {name: digest(content) for name, content in payloads.items()},
        "computed_at": {name: datetime.fromtimestamp(path.stat().st_mtime, UTC).isoformat(timespec="seconds")
                        for name, path in evidence_paths().items()},
    })


@st.cache_data(max_entries=4, show_spinner=False)
def decode_evidence(contents):
    """Reuse parsed, structurally checked evidence while its bytes remain unchanged."""
    evidence = {}
    for name, content in contents.items():
        try:
            value = json.loads(content)
            if not isinstance(value, dict):
                raise ValueError("Expected a JSON object")
            if name in REPORTS and (not isinstance(value["rows"], list)
                                    or any(not isinstance(row, dict) for row in value["rows"])):
                raise ValueError("Invalid report rows")
            if name == "profile" and (not isinstance(value["years"], dict)
                                      or not isinstance(value["payloads"]["cross_file_distinct_keys"], int)):
                raise ValueError("Invalid profile evidence")
            if name == "audit":
                coverage = value["coverage"]["rows"]
                if (not isinstance(coverage, list) or len(coverage) != 1
                        or not isinstance(coverage[0], list) or len(coverage[0]) != 9):
                    raise ValueError("Invalid coverage evidence")
        except (ValueError, KeyError, TypeError) as error:
            path = evidence_paths().get(name)
            raise DashboardDataError(
                f"The dashboard evidence JSON is malformed: {local_path(path) if path else name}. "
                "Restore or regenerate the matching evidence package. See docs/team_setup.md."
            ) from error
        evidence[name] = value
    return evidence


def local_path(path):
    """Describe a project file without exposing a machine-specific parent path."""
    try:
        return path.relative_to(ROOT).as_posix()
    except ValueError:
        return path.name


def read_local_release():
    """Read the registered runtime package without requiring original raw inputs."""
    paths = evidence_paths()
    payloads, missing, unreadable = {}, [], []
    for name, path in {"release": RELEASE, **paths}.items():
        try:
            payloads[name] = path.read_bytes()
        except FileNotFoundError:
            missing.append(name)
        except OSError:
            unreadable.append(name)
    locations = {"release": RELEASE, **paths}
    problems = []
    if missing == ["release"] and not unreadable:
        problems.append(
            f"The local dashboard release registration is missing: {local_path(RELEASE)}. "
            "With the matching evidence and database in place, run "
            "python -m src.dashboard_data --publish-existing, then repeat --check."
        )
    elif missing:
        problems.append(
            "Missing dashboard files: " + ", ".join(local_path(locations[name]) for name in missing)
            + ". Restore the matching database and pinned evidence package from the release owner. "
            "See docs/team_setup.md."
        )
    if unreadable:
        problems.append(
            "Unreadable dashboard files: " + ", ".join(local_path(locations[name]) for name in unreadable)
            + ". Check file access or restore the matching evidence package. See docs/team_setup.md."
        )
    if problems:
        raise DashboardDataError("\n".join(problems))
    try:
        release = json.loads(payloads.pop("release"))
        hashes = release["files"]
        timestamps = release["computed_at"]
        if (not isinstance(release, dict) or not isinstance(hashes, dict)
                or not isinstance(timestamps, dict) or set(hashes) != set(paths)
                or set(timestamps) != set(paths)):
            raise ValueError("Invalid registration fields")
        for value in (release["signature"], *hashes.values()):
            if not isinstance(value, str) or len(value) != 64 or any(
                character not in "0123456789abcdef" for character in value
            ):
                raise ValueError("Invalid checksum")
        for value in (release["published_at"], *timestamps.values()):
            if not isinstance(value, str) or datetime.fromisoformat(value).tzinfo is None:
                raise ValueError("Invalid release timestamp")
    except (ValueError, KeyError, TypeError, AttributeError) as error:
        raise DashboardDataError(
            f"The dashboard release registration is malformed: {local_path(RELEASE)}. "
            "Restore the intended release or follow docs/dashboard_architecture.md to verify and register it again."
        ) from error
    return release, payloads, decode_evidence(payloads)


def verify_release(live, release, contents, evidence):
    """Reject a changed live release or any changed evidence bytes."""
    if release["signature"] != live_signature(live):
        raise DashboardDataError("The selected source release or national cache changed. Ask the team to verify and refresh the dashboard release.")
    if release["files"] != {name: digest(content) for name, content in contents.items()}:
        raise DashboardDataError("The analytical exports changed. Ask the team to verify and refresh the dashboard release.")
    return live, release, evidence


def load_release():
    """Check live and local identities on each interaction before displaying results."""
    release, contents, evidence = read_local_release()
    return verify_release(read_live(), release, contents, evidence)


def check_release():
    """Report independent local-file and database problems without changing either."""
    problems = []
    try:
        release, contents, evidence = read_local_release()
    except DashboardDataError as error:
        problems.append(str(error))
    try:
        live = read_live()
    except DashboardDataError as error:
        problems.append(str(error))
    if problems:
        raise DashboardDataError("\n".join(problems))
    return verify_release(live, release, contents, evidence)


def main(argv=None):
    """Check the local dashboard setup or register reviewed analytical outputs."""
    parser = argparse.ArgumentParser(description=main.__doc__)
    operations = parser.add_mutually_exclusive_group(required=True)
    operations.add_argument("--check", action="store_true", help="Check local files and the live release without writing")
    operations.add_argument("--publish-existing", action="store_true",
                            help="Register exports that the team verified against the current historical inputs")
    args = parser.parse_args(argv)
    try:
        if args.check:
            check_release()
        else:
            publish_existing()
    except (DashboardDataError, OSError, ValueError, KeyError, TypeError) as error:
        print(f"Dashboard release {'check' if args.check else 'registration'} failed. {error}", file=sys.stderr)
        return 1
    print("Dashboard release check passed." if args.check else "Verified and registered the dashboard release.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
