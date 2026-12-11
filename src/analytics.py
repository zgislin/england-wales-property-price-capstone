"""Deploy checksum-pinned reporting controls and reusable property price views."""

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
    """Generate one ordinary view from the common grain and calculation contract."""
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
    """Resolve the explicitly profiled file checksums and exclude unselected revisions."""
    approved = []
    for source in sources:
        key = ("PRICE_PAID", source.path, manifest[source.path]["sha256"])
        slot = 1 if source.path.endswith("-part1.csv") else 2 if source.path.endswith("-part2.csv") else 0
        approved.append((registered[key], int(source.release), slot))
    return approved


def provisional_rows(connection, geo, cpih):
    """Admit a uniquely registered and reconciled whole 2026 file, if present."""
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
    """Register the validated reporting list and official May 2026 display names."""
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
    names = [(geo, kind, code, name, f"May 2026 ONSPD Documents/{kind}")
             for kind in ("CTRY", "RGN") for code, name in lookups[kind].items()]
    names.extend((geo, "CTRY", code, name, "May 2026 ONSPD User Guide, Annex A")
                 for code, name in COUNTRY_NAMES.items() if code not in lookups["CTRY"])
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
    """Create ordinary views and scoped reporting tables in one atomic transaction."""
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
    """Deploy the analytical layer to the verified local development database."""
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
    """Materialise only the small national rollup and time a representative query."""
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
