"""Keep the dashboard's database and exported reports on the same release.

The app reads small, precomputed results rather than rebuilding the full
analysis on every click. Before serving them, it compares the database's selected
source identities and national results with the locally registered fingerprints.
It also checks the bytes of each exported report. Changed or missing evidence
stops the app from silently presenting a mixture of releases.

``--publish-existing`` registers outputs after business validation. ``--check``
only reads and verifies them. A fingerprint detects a change in recorded bytes;
it is not a publisher's digital signature or a scan of every underlying fact row.
"""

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
    """Carry a safe, actionable setup message to the CLI or dashboard."""


def digest(content):
    """Fingerprint exact bytes so a replaced file cannot reuse an old release."""
    return hashlib.sha256(content).hexdigest()


def read_live():
    """Read selected sources, inflation metadata and national rows consistently.

    Repeatable read keeps all three queries on one database snapshot. The reader
    account and read-only transaction provide separate safeguards against writes;
    a short timeout prevents an interactive request from waiting indefinitely.
    """
    try:
        with connect_dashboard() as connection:
            connection.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            connection.execute("SELECT set_config('statement_timeout', %s, TRUE)", ("5s",))
            verify_target(connection)
            snapshots = connection.execute("""
                SELECT approved.sale_year, approved.slot, source.source_key, source.sha256
                FROM analytics.approved_property_snapshot AS approved
                JOIN core.source_file AS source USING (source_file_id)
                ORDER BY approved.sale_year, approved.slot
            """).fetchall()
            reference = connection.execute("""
                SELECT geography_file.source_key, geography_file.sha256, geography_file.release_label,
                       inflation_file.source_key, inflation_file.sha256, inflation_file.release_label,
                       policy.reference_month::text, inflation.index_value::text
                FROM analytics.reference_release AS policy
                JOIN core.source_file AS geography_file
                  ON geography_file.source_file_id = policy.geography_source_file_id
                JOIN core.source_file AS inflation_file
                  ON inflation_file.source_file_id = policy.cpih_source_file_id
                JOIN core.dim_inflation AS inflation
                  ON (inflation.source_file_id, inflation.month_start)
                     = (inflation_file.source_file_id, policy.reference_month)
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
        # Driver errors can contain connection details. Show only our own message.
        raise DashboardDataError("Could not read the local analytical database. Check PostgreSQL and the local configuration for dashboard_reader.") from error
    if not snapshots or not reference or not national:
        raise DashboardDataError("The database is missing its analytical release or national cache.")
    return {"snapshots": snapshots, "reference": reference, "national": national}


def live_signature(live):
    """Make the same fingerprint for the same source identities and national values.

    Sorting dictionary keys makes serialization independent of insertion order.
    SQL query ordering still matters for the rows inside the lists and tuples.
    """
    return digest(json.dumps(live, sort_keys=True).encode())


def read_json(path):
    """Read existing evidence without generating a substitute for a missing file."""
    return json.loads(path.read_bytes())


def evidence_paths():
    """Keep one inventory shared by publication, checking and app loading."""
    paths = {}
    for name in REPORTS:
        paths[name] = REPORT_DIR / f"{name}.json"
    paths["profile"] = PROFILE
    paths["audit"] = AUDIT
    return paths


def publish_existing():
    """Validate existing reports before recording a local release registration.

    The historical plan pins source files by checksum. Each whole annual file has
    slot 0; a split year has slots 1 and 2. Matching those identities prevents
    exports from one file selection being registered against another database.
    """
    live = read_live()
    sources, manifest = selected_inputs(read_json(PLAN))
    expected = []
    for source in sources:
        slot = 0
        if source.path.endswith("-part1.csv"):
            slot = 1
        elif source.path.endswith("-part2.csv"):
            slot = 2
        expected.append((int(source.release), slot, source.path, manifest[source.path]["sha256"]))
    expected.sort()

    reference = live["reference"]
    # These slices follow the geography and inflation columns in read_live().
    selected_geography = reference[:2]
    selected_inflation = reference[3:5]
    if live["snapshots"] != expected or (
        selected_geography != (POSTCODES.path, manifest[POSTCODES.path]["sha256"])
        or selected_inflation != (CPIH.path, manifest[CPIH.path]["sha256"])
    ):
        raise DashboardDataError("The live source selection differs from the historical inputs.")
    payloads = {name: path.read_bytes() for name, path in evidence_paths().items()}
    evidence = {name: json.loads(content) for name, content in payloads.items()}
    reports = {name: evidence[name]["rows"] for name in REPORTS}
    differences = validate(reports, evidence["profile"])
    if live["national"] != reports["national"] or differences:
        raise DashboardDataError(f"National cache or business validation mismatch. {differences}")
    combined_sales = sum(row["transaction_count"] for row in reports["national"]
                         if row["population"] == "ALL")
    coverage = evidence["audit"]["coverage"]["rows"]
    coverage_matches = False
    if len(coverage) == 1:
        # The audit row stores total sales at position 1 and the CPIH index at 4.
        coverage_matches = coverage[0][1] == combined_sales and coverage[0][4] == reference[-1]
    if not coverage_matches:
        raise DashboardDataError("The coverage audit differs from the national cache or CPIH reference.")

    file_hashes = {}
    file_timestamps = {}
    for name, path in evidence_paths().items():
        file_hashes[name] = digest(payloads[name])
        # These are local file modification times, not publisher release dates.
        modified_at = datetime.fromtimestamp(path.stat().st_mtime, UTC)
        file_timestamps[name] = modified_at.isoformat(timespec="seconds")
    write_json(RELEASE, {
        "signature": live_signature(live),
        "published_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "files": file_hashes,
        "computed_at": file_timestamps,
    })


@st.cache_data(max_entries=4, show_spinner=False)
def decode_evidence(contents):
    """Cache parsing by file bytes so replacing a file invalidates its cached value.

    Basic shape checks turn unreadable evidence into an actionable message before
    a page tries to use it. Business reconciliation happens during publication.
    """
    evidence = {}
    for name, content in contents.items():
        try:
            value = json.loads(content)
            if not isinstance(value, dict):
                raise ValueError("Expected a JSON object")
            if name in REPORTS:
                rows = value["rows"]
                if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
                    raise ValueError("Invalid report rows")
            if name == "profile":
                if (not isinstance(value["years"], dict)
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
    """Use portable error paths instead of exposing a person's parent directories."""
    try:
        return path.relative_to(ROOT).as_posix()
    except ValueError:
        return path.name


def read_local_release():
    """Check the complete runtime package before a page consumes any report.

    Serving an already registered release needs the compact evidence, not all raw
    downloads. Distinguish a missing registration from a missing data package:
    the publish command can create the former but cannot manufacture the latter.
    """
    paths = evidence_paths()
    locations = {"release": RELEASE, **paths}
    payloads = {}
    missing = []
    unreadable = []
    for name, path in locations.items():
        try:
            payloads[name] = path.read_bytes()
        except FileNotFoundError:
            missing.append(name)
        except OSError:
            unreadable.append(name)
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
        if not isinstance(release, dict):
            raise ValueError("Expected a registration object")
        hashes = release["files"]
        timestamps = release["computed_at"]
        if (not isinstance(hashes, dict) or not isinstance(timestamps, dict) or set(hashes) != set(paths)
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
    """Stop serving mixed releases when either recorded database values or files change."""
    if release["signature"] != live_signature(live):
        raise DashboardDataError("The selected source release or national cache changed. Ask the team to verify and refresh the dashboard release.")
    if release["files"] != {name: digest(content) for name, content in contents.items()}:
        raise DashboardDataError("The analytical exports changed. Ask the team to verify and refresh the dashboard release.")
    return live, release, evidence


def load_release():
    """Recheck release identity on every rerun, even when JSON parsing is cached."""
    release, contents, evidence = read_local_release()
    return verify_release(read_live(), release, contents, evidence)


def check_release():
    """Collect file and connection problems so setup can fix both in one pass.

    Unlike publication, this path performs no writes. Checking the database even
    after a file error helps a clean clone reveal all of its missing prerequisites.
    """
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
    """Choose an explicit read-only check or registration of reviewed outputs.

    Requiring one mode avoids accidentally publishing a release when a learner
    only intended to inspect setup. The return code lets shell scripts stop on
    failure before starting the dashboard.
    """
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
