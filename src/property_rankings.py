"""Precompute four residential rankings; dashboard clicks read a tiny local file.

A home means the normalized (full postcode, house, unit, street) address tuple.
This is an address identity in the recorded data, not a legal property identifier.
Maintenance joins the source once into a temporary table ordered by postcode.
The four aggregations then work on one postcode area at a time.
Only each partition's ten candidates leave PostgreSQL; merging those candidates
is exact because one home or full postcode cannot span two postcode areas.
"""

import argparse
import json
import logging
from datetime import UTC, datetime
from pathlib import Path
from shutil import disk_usage
from time import perf_counter

import psycopg
from psycopg.rows import dict_row

from .analysis import REPORT_DIR, execute_report
from .dashboard_data import DashboardDataError, digest, live_signature, load_release
from .database import ConfigurationError, ROOT, connect, verify_target
from .historical import write_json as atomic_write_json

LOG = logging.getLogger(__name__)
CACHE = REPORT_DIR / "property_rankings.json"
QUERY = ROOT / "sql/dql/property_rankings.sql"
KINDS = ("most_traded_homes", "busiest_full_postcodes", "largest_price_increases", "most_expensive_homes")
METRICS = {
    "most_traded_homes": "sale_count",
    "busiest_full_postcodes": "sale_count",
    "largest_price_increases": "price_increase_gbp",
    "most_expensive_homes": "price_gbp",
}
STATISTICS = ("eligible_sale_count", "home_count", "full_postcode_count", "positive_increase_home_count")
MIN_FREE_BYTES = 80 * 1024**3
SCHEMA_VERSION = 1
SCOPE = {
    "first_year": 1995, "last_year": 2025,
    "property_types": ["D", "S", "T", "F"],
    "populations": ["A", "ALL"],
    "sales": "Approved complete source records, positive price, matched valid full postcode and nonblank house.",
    "home_identity": ["postcode", "house", "unit", "street"],
    "address_normalization": "Uppercase and trim; blank optional unit/street become empty strings.",
    "growth": "Positive nominal pound change from earliest to latest recorded date; different dates required; conflicting endpoint prices excluded.",
    "most_expensive": "Highest recorded price per home; earliest date if that price recurs.",
    "ties": "Descending ranking value, then postcode, house, unit and street in Unicode order.",
}


def queries():
    """Keep source extraction and partition SQL reviewable in one SQL file."""
    source_sql, partition_sql = QUERY.read_text(encoding="utf-8").split("-- PARTITION QUERY\n", 1)
    return source_sql, partition_sql


def ranking_key(kind, row):
    """Match SQL's C-collation tie order when merging the small candidate lists."""
    return (-row[METRICS[kind]], *(row.get(key, "") for key in ("postcode", "house", "unit", "street")))


def merge_partition(rankings, partition):
    """Keep ten candidates per list, so Python memory never grows with raw sales."""
    for kind in KINDS:
        rankings[kind] = sorted(rankings[kind] + partition[kind], key=lambda row: ranking_key(kind, row))[:10]


def payload_hash(payload):
    """Detect accidental cache edits independently of the database release marker."""
    contents = {key: value for key, value in payload.items() if key != "payload_sha256"}
    return digest(json.dumps(contents, sort_keys=True, separators=(",", ":")).encode())


def load_rankings(signature, population):
    """Read precomputed lists only when they belong to the requested live release.

    Importing this module and reading rankings never opens an admin connection or
    refreshes the cache. A mismatch gives an explicit maintenance instruction.
    """
    if population not in {"A", "ALL"}:
        raise ValueError("Ranking population must be A or ALL.")
    message = "Property rankings are unavailable or belong to a different release. Run python -m src.property_rankings --refresh."
    try:
        payload = json.loads(CACHE.read_bytes())
        if (payload["schema_version"] != SCHEMA_VERSION or payload["signature"] != signature
                or payload["scope"] != SCOPE or payload["payload_sha256"] != payload_hash(payload)):
            raise ValueError("Cache release, definition or fingerprint differs")
        rankings = payload["populations"][population]
        for kind in KINDS:
            rows = rankings[kind]
            if not isinstance(rows, list) or len(rows) > 10 or any(not isinstance(row, dict) for row in rows):
                raise ValueError("Invalid ranking rows")
            if rows != sorted(rows, key=lambda row: ranking_key(kind, row)):
                raise ValueError("Unordered ranking rows")
        return rankings
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise DashboardDataError(message) from error


def verify_snapshot(connection, live):
    """Check source selection and national values inside the build's DB snapshot.

    A separate before/after file check alone would leave a race before the first
    query. These source identities pin the exact repeatable-read snapshot too.
    """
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
    snapshot = {"snapshots": snapshots, "reference": reference,
                "national": execute_report(connection, "national")["rows"]}
    if live_signature(snapshot) != live_signature(live):
        raise RuntimeError("The database release changed before the rankings snapshot began.")


def partition_bounds(connection):
    """Divide the approved postcode reference into non-overlapping area ranges."""
    areas = connection.execute("""
        SELECT DISTINCT substring(g.normalized_postcode FROM '^[A-Z]+') AS area
        FROM core.dim_geography AS g
        JOIN analytics.reference_release AS policy ON g.source_file_id = policy.geography_source_file_id
        WHERE g.normalized_postcode ~ '^(GIR0AA|[A-Z]{1,2}[0-9][A-Z0-9]?[0-9][A-Z]{2})$'
        ORDER BY area
    """).fetchall()
    for area, in areas:
        # Including the following digit prevents area B from also matching BA.
        yield area + "0", area + ":"


def refresh():
    """Build against one snapshot, then atomically publish a pinned cache.

    Sort/hash operations may spill to PostgreSQL temporary files. The 64 GiB
    spill cap excludes explicit temporary tables/indexes, so the separate 80 GiB
    free-space guard also leaves room for those session relations.
    The shared maintenance advisory lock avoids concurrent project maintenance.
    The source join and postcode sort run once; temporary data is never exposed
    to dashboard users or copied through Python.
    """
    live, _, _ = load_release()
    signature = live_signature(live)
    started = perf_counter()
    populations = {population: {kind: [] for kind in KINDS} for population in ("A", "ALL")}
    statistics = {population: dict.fromkeys(STATISTICS, 0) for population in populations}
    source_sql, statement = queries()
    with connect() as connection:
        connection.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        verify_target(connection)
        connection.execute("SELECT pg_advisory_xact_lock(313426899)")
        verify_snapshot(connection, live)
        directory, = connection.execute("SHOW data_directory").fetchone()
        if disk_usage(Path(directory)).free < MIN_FREE_BYTES:
            raise RuntimeError("Allow at least 80 GiB free on the PostgreSQL volume.")
        connection.execute("SET LOCAL work_mem = '128MB'")
        connection.execute("SET LOCAL temp_file_limit = '64GB'")
        connection.execute("SET LOCAL statement_timeout = '60min'")
        # PostgreSQL requires a writable transaction for CREATE TEMP TABLE. These
        # are the only writes: session tables/indexes dropped at transaction end.
        LOG.info("Joining the approved residential source records once into a sorted session table")
        tick = perf_counter()
        source_count = connection.execute(source_sql).rowcount
        LOG.info("Session source table built in %.1fs; creating its postcode index", perf_counter() - tick)
        tick = perf_counter()
        connection.execute("CREATE INDEX property_ranking_sales_postcode_idx ON pg_temp.property_ranking_sales (postcode)")
        connection.execute("ANALYZE pg_temp.property_ranking_sales")
        LOG.info("Session postcode index and statistics ready in %.1fs", perf_counter() - tick)
        partitions = list(partition_bounds(connection))
        with connection.cursor(row_factory=dict_row) as cursor:
            for number, (lower, upper) in enumerate(partitions, 1):
                tick = perf_counter()
                cursor.execute(statement, {"lower": lower, "upper": upper})
                for partition in cursor.fetchall():
                    population = partition["population"]
                    merge_partition(populations[population], partition)
                    for key in STATISTICS:
                        statistics[population][key] += partition["statistics"][key]
                LOG.info("Partition %s/%s %s completed in %.1fs", number, len(partitions), lower[:-1], perf_counter() - tick)
    if source_count >= 0 and statistics["ALL"]["eligible_sale_count"] != source_count:
        raise RuntimeError("Partition sale counts do not reconcile to the session source table.")
    for population, counts in statistics.items():
        national_count = sum(row["transaction_count"] for row in live["national"]
                             if row["population"] == population)
        if not (counts["positive_increase_home_count"] <= counts["home_count"]
                <= counts["eligible_sale_count"] <= national_count
                and counts["full_postcode_count"] <= counts["home_count"]):
            raise RuntimeError("Ranking scope counts do not reconcile to the approved release.")
    if any(statistics["A"][key] > statistics["ALL"][key] for key in ("eligible_sale_count", "home_count", "full_postcode_count")):
        raise RuntimeError("Category A scope exceeds the combined population.")
    # A slow build must never overwrite the cache after its approved release changes.
    if live_signature(load_release()[0]) != signature:
        raise RuntimeError("The dashboard release changed during the rankings build.")
    payload = {
        "schema_version": SCHEMA_VERSION, "signature": signature,
        "built_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "scope": SCOPE, "statistics": statistics, "partition_count": len(partitions),
        "populations": populations,
    }
    payload["payload_sha256"] = payload_hash(payload)
    atomic_write_json(CACHE, payload)
    LOG.info("Published property rankings in %.1fs (%s eligible residential records)",
             perf_counter() - started, statistics["ALL"]["eligible_sale_count"])
    return payload


def main(argv=None):
    """Require --refresh so inspecting this module cannot start a large build."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--refresh", action="store_true", required=True)
    parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    try:
        refresh()
    except (ConfigurationError, DashboardDataError, psycopg.Error, OSError, RuntimeError) as error:
        raise SystemExit(f"Could not refresh property rankings ({type(error).__name__}): {error}") from error


if __name__ == "__main__":
    main()
