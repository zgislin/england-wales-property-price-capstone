"""Build the reporting layer over approved property and reference snapshots.

Small control tables pin source checksums and display names; ordinary views
expose inflation-adjusted transactions and annual rollups at each geography.
An optional national materialized view caches only the compact aggregate,
leaving detailed transaction data in its existing tables.
"""

import argparse
import json
import logging
from decimal import Decimal
from time import perf_counter
from zipfile import ZipFile

from .clean import COUNTRY_NAMES, geography_lookups
from .config import CPIH, POSTCODES
from .database import ROOT, connect, verify_target
from .historical import OUTPUT, PLAN, selected_inputs, verified_file, write_json

LOG = logging.getLogger(__name__)
ROLLUPS = {
    "national": ("'EW'::TEXT", "'England and Wales'::TEXT"),
    "region": ("p.region_code", "p.region_name"),
    "country": ("p.country_code", "p.country_name"),
    "property_type": ("p.property_type_code", "p.property_type_name"),
    "postcode_area": ("p.postcode_area", "p.postcode_area"),
    "postcode_district": ("p.postcode_district", "p.postcode_district"),
    "postcode_sector": ("p.postcode_sector", "p.postcode_sector"),
}


def annual_sql(level):
    """Return annual rollup SQL for a predefined reporting level.

    Each sale contributes to ALL and category A sales also contribute to A, so
    the populations remain comparable without discarding category B evidence.
    A median interpolates the two middle values for even counts. Real prices
    are rounded to integer pennies before interpolation, then scaled back to
    pounds; this preserves the intended penny or half-penny median precision.
    Groups below 30 sales remain visible with a low-volume flag.
    """
    key, name = ROLLUPS[level]
    return f"""
        CREATE OR REPLACE VIEW analytics.vw_annual_{level} AS
        SELECT p.sale_year, p.year_status, pop.population,
               {key} AS group_key, {name} AS group_name,
               COUNT(*) AS transaction_count, COUNT(p.real_price_gbp) AS real_price_count,
               COUNT(*) < 30 AS low_volume,
               MIN(p.nominal_price_gbp) AS min_nominal_gbp,
               MAX(p.nominal_price_gbp) AS max_nominal_gbp,
               (PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY p.nominal_price_gbp))::NUMERIC
                   AS median_nominal_gbp,
               ROUND(AVG(p.nominal_price_gbp), 2) AS mean_nominal_gbp,
               (PERCENTILE_CONT(0.5) WITHIN GROUP
                   (ORDER BY ROUND(p.real_price_gbp * 100)::BIGINT))::NUMERIC / 100 AS median_real_gbp,
               ROUND(AVG(ROUND(p.real_price_gbp, 2)), 2) AS mean_real_gbp
        FROM analytics.vw_property_transactions AS p
        CROSS JOIN LATERAL (
            SELECT 'ALL'::TEXT AS population
            UNION ALL SELECT 'A'::TEXT WHERE p.ppd_category = 'A'
        ) AS pop
        GROUP BY p.sale_year, p.year_status, pop.population, 4, 5;
    """


def approved_rows(sources, manifest, registered):
    """Return (source ID, year, slot) rows for the explicitly profiled checksums.

    Slot 0 means a whole-year file; slots 1 and 2 identify the split pair. The
    source-selection view uses these slots to exclude incomplete or overlapping
    bundles, while checksum lookup prevents a revised file being auto-approved.
    """
    approved = []
    for source in sources:
        key = ("PRICE_PAID", source.path, manifest[source.path]["sha256"])
        if source.path.endswith("-part1.csv"):
            slot = 1
        elif source.path.endswith("-part2.csv"):
            slot = 2
        else:
            slot = 0
        approved.append((registered[key], int(source.release), slot))
    return approved


def provisional_rows(connection, geo, cpih):
    """Return an optional reconciled 2026 whole-file control row.

    A unique registered snapshot must have balanced staging/fact counts, only
    2026 dates and the pinned geography/CPIH IDs. It remains provisional so a
    partial current year cannot be presented as a complete annual comparison.
    """
    rows = connection.execute("""
        SELECT source_file_id FROM core.source_file
        WHERE dataset = 'PRICE_PAID' AND source_key = 'price_paid/pp-2026.csv'
          AND release_label = '2026'
    """).fetchall()
    if not rows:
        return []
    if len(rows) != 1:
        raise ValueError("Multiple provisional snapshots exist. Approve a specific checksum first.")
    identifier, = rows[0]
    staging, facts, invalid = connection.execute("""
        SELECT (SELECT COUNT(*) FROM staging.price_paid WHERE source_file_id = %s),
               COUNT(*), COUNT(*) FILTER (WHERE
                   transfer_date IS NULL OR transfer_date < DATE '2026-01-01'
                   OR transfer_date >= DATE '2027-01-01'
                   OR inflation_source_file_id IS DISTINCT FROM %s
                   OR geography_source_file_id IS DISTINCT FROM %s)
        FROM core.fact_transactions WHERE source_file_id = %s
    """, (identifier, cpih, geo, identifier)).fetchone()
    if facts and facts == staging and not invalid:
        return [(identifier, 2026, 0)]
    raise ValueError("The registered 2026 snapshot has not passed provisional reporting checks.")


def seed_controls(connection):
    """Seed and verify source approvals, reference IDs and official display names.

    All controls come from checksum-pinned files. Replaying this operation is
    safe only when existing rows equal the full expected seed; ON CONFLICT alone
    would silently retain stale or extra approvals. March 2026 is the fixed
    purchasing-power reference for every inflation-adjusted transaction.
    """
    plan = json.loads(PLAN.read_text(encoding="utf-8"))
    sources, manifest = selected_inputs(plan)
    registered = {(dataset, path, checksum): identifier
                  for dataset, path, checksum, identifier in connection.execute(
        "SELECT dataset, source_key, sha256, source_file_id FROM core.source_file"
    )}
    geo = registered["ONSPD", POSTCODES.path, manifest[POSTCODES.path]["sha256"]]
    cpih = registered["CPIH_L522", CPIH.path, manifest[CPIH.path]["sha256"]]
    reference = connection.execute("""
        SELECT index_value FROM core.dim_inflation
        WHERE source_file_id = %s AND month_start = DATE '2026-03-01'
    """, (cpih,)).fetchone()
    if reference != (Decimal("140.8"),):
        raise ValueError("The pinned CPIH release does not provide the expected March 2026 index")
    snapshots = approved_rows(sources, manifest, registered) + provisional_rows(connection, geo, cpih)
    connection.execute("""
        INSERT INTO analytics.reference_release VALUES (TRUE, %s, %s, DATE '2026-03-01')
        ON CONFLICT DO NOTHING
    """, (geo, cpih))
    if connection.execute("""
        SELECT geography_source_file_id, cpih_source_file_id FROM analytics.reference_release
    """).fetchall() != [(geo, cpih)]:
        raise ValueError("Existing reporting reference release differs from the verified inputs")
    with ZipFile(verified_file(POSTCODES, manifest)) as archive:
        lookups = geography_lookups(archive)
    names = []
    for kind in ("CTRY", "RGN"):
        for code, name in lookups[kind].items():
            names.append((geo, kind, code, name, f"May 2026 ONSPD Documents/{kind}"))
    for code, name in COUNTRY_NAMES.items():
        if code not in lookups["CTRY"]:
            names.append((geo, "CTRY", code, name, "May 2026 ONSPD User Guide, Annex A"))
    with connection.cursor() as cursor:
        cursor.executemany("INSERT INTO analytics.approved_property_snapshot VALUES (%s, %s, %s) "
                           "ON CONFLICT DO NOTHING", snapshots)
        cursor.executemany("INSERT INTO analytics.geography_name VALUES (%s, %s, %s, %s, %s) "
                           "ON CONFLICT DO NOTHING", names)
    for table, expected in (("approved_property_snapshot", snapshots), ("geography_name", names)):
        # Table names are fixed internal constants; verify the full seed on any replay.
        if set(connection.execute(f"SELECT * FROM analytics.{table}").fetchall()) != set(expected):
            raise ValueError(f"Existing analytics.{table} differs from approved data")
    connection.execute("ANALYZE analytics.approved_property_snapshot, analytics.reference_release, analytics.geography_name")
    LOG.info("Approved %s snapshot files and seeded %s geography names", len(snapshots), len(names))


def deploy(connection):
    """Deploy reporting controls and views inside the caller's atomic transaction.

    The shared advisory lock prevents deployment racing with ingestion. A failed
    seed or view statement rolls back the layer together rather than exposing a
    mixture of old and new reporting definitions.
    """
    verify_target(connection)
    connection.execute("SELECT pg_advisory_xact_lock(313426899)")
    connection.execute((ROOT / "sql/ddl/analytics_foundation.sql").read_text(encoding="utf-8"))
    seed_controls(connection)
    for level in ROLLUPS:
        connection.execute(annual_sql(level))
    union = " UNION ALL ".join(
        f"SELECT '{level}'::TEXT AS reporting_level, v.* FROM analytics.vw_annual_{level} AS v"
        for level in ROLLUPS
    )
    connection.execute("CREATE OR REPLACE VIEW analytics.vw_annual_prices AS " + union)
    connection.execute((ROOT / "sql/ddl/analytics_growth.sql").read_text(encoding="utf-8"))


def main():
    """Deploy reporting views, or refresh the national cache with --cache-national.

    The connection context commits only after deployment or refresh completes.
    Cache timing evidence is written afterward so it describes committed work.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache-national", action="store_true",
                        help="build or refresh the small national summary cache")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    with connect() as connection:
        if args.cache_national:
            results = cache_national(connection)
        else:
            deploy(connection)
    if args.cache_national:
        write_json(OUTPUT / "analytics_cache.json", results)
        LOG.info("National cache results: %s", results)


def cache_national(connection):
    """Refresh the compact national cache and return its size, timing and sample.

    A materialized view stores results for faster repeated dashboard reads.
    Reconcile its complete ALL population to the current independent source
    profile before commit; a successful refresh alone does not prove coverage.
    """
    verify_target(connection)
    connection.execute("SELECT pg_advisory_xact_lock(313426899)")
    started = perf_counter()
    connection.execute("""
        CREATE MATERIALIZED VIEW IF NOT EXISTS analytics.mv_annual_national AS
        SELECT * FROM analytics.vw_annual_national WITH NO DATA;
        CREATE UNIQUE INDEX IF NOT EXISTS mv_annual_national_year_population_idx
            ON analytics.mv_annual_national (sale_year, population);
        REFRESH MATERIALIZED VIEW analytics.mv_annual_national;
        ANALYZE analytics.mv_annual_national;
    """)
    seconds = round(perf_counter() - started, 2)
    rows, complete_rows, size = connection.execute("""
        SELECT COUNT(*), SUM(transaction_count) FILTER (
                   WHERE population = 'ALL' AND year_status = 'COMPLETE'),
               PG_TOTAL_RELATION_SIZE('analytics.mv_annual_national')
        FROM analytics.mv_annual_national
    """).fetchone()
    profile = json.loads((OUTPUT / "profile.json").read_text(encoding="utf-8"))
    if complete_rows != profile["total_rows"]:
        raise ValueError("The complete national cache count differs from the approved source profile")
    plan, = connection.execute("""
        EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON)
        SELECT population, transaction_count, median_nominal_gbp, median_real_gbp
        FROM analytics.mv_annual_national WHERE sale_year = 2025 ORDER BY population
    """).fetchone()
    sample = connection.execute("""
        SELECT population, transaction_count, median_nominal_gbp, median_real_gbp
        FROM analytics.mv_annual_national WHERE sale_year = 2025 ORDER BY population
    """).fetchall()
    return {"rows": rows, "complete_transactions": int(complete_rows), "total_bytes": size,
            "refresh_seconds": seconds, "plan": plan[0],
            "sample": [[str(value) for value in row] for row in sample]}


if __name__ == "__main__":
    main()
