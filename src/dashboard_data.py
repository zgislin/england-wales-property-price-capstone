"""Read and verify the compact data served by the local dashboard."""

import argparse
import hashlib
import json
from datetime import UTC, datetime

import psycopg
import streamlit as st

from .analysis import REPORT_DIR, execute_report
from .business_validation import validate
from .config import CPIH, POSTCODES
from .database import ConfigurationError, connect_dashboard, verify_target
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
    except (ConfigurationError, psycopg.Error, OSError) as error:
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
    """Reuse parsed evidence while the exact input bytes remain unchanged."""
    return {name: json.loads(content) for name, content in contents.items()}


def load_release():
    """Check live and local identities on each interaction before displaying results."""
    try:
        release = read_json(RELEASE)
        live = read_live()
        if release["signature"] != live_signature(live):
            raise DashboardDataError("The selected source release or national cache changed. Ask the team to verify and refresh the dashboard release.")
        contents = {name: path.read_bytes() for name, path in evidence_paths().items()}
        if release["files"] != {name: digest(content) for name, content in contents.items()}:
            raise DashboardDataError("The analytical exports changed. Ask the team to verify and refresh the dashboard release.")
        return live, release, decode_evidence(contents)
    except (OSError, ValueError, KeyError) as error:
        raise DashboardDataError("The validated dashboard release is missing or unreadable. See the team setup guide.") from error


def main():
    """Verify and register locally reviewed analytical outputs."""
    parser = argparse.ArgumentParser(description=main.__doc__)
    parser.add_argument("--publish-existing", action="store_true", required=True,
                        help="Register exports that the team verified against the current historical inputs")
    parser.parse_args()
    try:
        publish_existing()
    except (DashboardDataError, OSError, ValueError, KeyError) as error:
        parser.exit(1, f"Dashboard release failed. {error}\n")
    print("Verified and registered the dashboard release.")


if __name__ == "__main__":
    main()
