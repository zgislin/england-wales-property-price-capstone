"""Build and read the release-pinned annual postcode aggregates."""

import argparse
import logging
import re
from pathlib import Path
from shutil import disk_usage
from time import perf_counter

import psycopg
from psycopg import sql

from .business_validation import growth
from .dashboard_data import DashboardDataError, live_signature, load_release
from .database import ConfigurationError, ROOT, connect, connect_dashboard, verify_target

LOG = logging.getLogger(__name__)
FIRST_YEAR = 1995
LAST_YEAR = 2025
MIN_FREE_BYTES = 25 * 1024**3


def validate_hierarchy(connection):
    """Confirm child counts reconcile to every named parent and population."""
    differences, = connection.execute("""
        WITH counts AS (
            SELECT level, area, district, population, sale_year, sum(transaction_count) AS sales
            FROM analytics.mv_postcode_annual
            WHERE area <> ''
            GROUP BY level, area, district, population, sale_year
        ), child_totals AS (
            SELECT CASE level WHEN 'district' THEN 'area' ELSE 'district' END AS level,
                   area, CASE level WHEN 'district' THEN '' ELSE district END AS district,
                   population, sale_year, sum(sales) AS sales
            FROM counts WHERE level IN ('district', 'sector')
            GROUP BY 1, 2, 3, 4, 5
        ), parent_totals AS (
            SELECT * FROM counts WHERE level IN ('area', 'district')
        )
        SELECT count(*)
        FROM parent_totals p FULL JOIN child_totals c USING (level, area, district, population, sale_year)
        WHERE p.sales IS DISTINCT FROM c.sales
    """).fetchone()
    if differences:
        raise RuntimeError(f"Postcode hierarchy counts differ for {differences} parent groups.")


def refresh():
    """Build exact aggregates in one maintenance transaction and grant read access."""
    live, _, _ = load_release()
    signature = live_signature(live)
    started = perf_counter()
    with connect() as connection:
        verify_target(connection)
        connection.execute("SELECT pg_advisory_xact_lock(313426899)")
        directory, = connection.execute("SHOW data_directory").fetchone()
        path = Path(directory)
        if disk_usage(path.anchor or path).free < MIN_FREE_BYTES:
            raise RuntimeError("Allow at least 25 GiB free on the PostgreSQL volume.")
        connection.execute("SET LOCAL work_mem = '128MB'")
        connection.execute("SET LOCAL temp_file_limit = '16GB'")
        connection.execute((ROOT / "sql/ddl/postcode_annual.sql").read_text(encoding="utf-8"))
        LOG.info("Refreshing annual postcode aggregates from the approved release")
        connection.execute("REFRESH MATERIALIZED VIEW analytics.mv_postcode_annual")
        totals = dict(
            ((year, population), count) for year, population, count in connection.execute("""
                SELECT sale_year, population, sum(transaction_count)
                FROM analytics.mv_postcode_annual WHERE level = 'area'
                GROUP BY sale_year, population
            """)
        )
        expected = {(row["sale_year"], row["population"]): row["transaction_count"] for row in live["national"]}
        if totals != expected or live_signature(load_release()[0]) != signature:
            raise RuntimeError("Postcode totals or release changed during the refresh.")
        validate_hierarchy(connection)
        connection.execute(sql.SQL("""
            CREATE OR REPLACE VIEW analytics.postcode_annual_release AS
            SELECT {}::text AS signature, now_at_refresh.refreshed_at
            FROM (VALUES ({}::timestamptz)) AS now_at_refresh(refreshed_at)
        """).format(sql.Literal(signature), sql.Literal(connection.execute("SELECT clock_timestamp()").fetchone()[0])))
        connection.execute("""
            GRANT SELECT ON analytics.mv_postcode_annual, analytics.postcode_annual_release TO dashboard_reader;
            ANALYZE analytics.mv_postcode_annual;
        """)
        result = connection.execute("""
            SELECT count(*), pg_total_relation_size('analytics.mv_postcode_annual')
            FROM analytics.mv_postcode_annual
        """).fetchone()
    LOG.info("Committed %s annual rows, %s bytes including index, in %.2fs", *result, perf_counter() - started)


def normalize(value):
    """Return a compact, case-insensitive postcode identifier."""
    return re.sub(r"\s+", "", value).upper()


def read_postcodes(signature, statement, params=()):
    """Execute a fixed aggregate query only when its release matches the dashboard."""
    try:
        with connect_dashboard() as connection:
            connection.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            connection.execute("SET LOCAL statement_timeout = '5s'")
            marker = connection.execute("SELECT signature FROM analytics.postcode_annual_release").fetchone()
            if marker != (signature,):
                raise DashboardDataError("Postcode aggregates belong to a different release. Refresh them before use.")
            cursor = connection.execute(statement, params)
            columns = [column.name for column in cursor.description]
            return [dict(zip(columns, row)) for row in cursor.fetchall()]
    except (ConfigurationError, psycopg.Error, OSError) as error:
        raise DashboardDataError("The annual postcode aggregates are unavailable. Check the local release and refresh them if needed.") from error


OPTIONS = """
    SELECT DISTINCT area, district, sector FROM analytics.mv_postcode_annual
    WHERE level = %s AND (%s = '' OR area = %s)
      AND (%s = '' OR district = %s)
    ORDER BY area, district, sector
"""
ANNUAL = """
    SELECT sale_year, population, transaction_count, median_nominal_gbp, median_real_gbp,
           mean_nominal_gbp, mean_real_gbp
    FROM analytics.mv_postcode_annual
    WHERE (level, area, district, sector, population) = (%s, %s, %s, %s, %s)
    ORDER BY sale_year
"""


def options(signature, level, area="", district=""):
    """Return only observed keys and their validated parent components."""
    return read_postcodes(signature, OPTIONS, (level, area, area, district, district))


def annual(signature, level, area, district, sector, population):
    """Return one postcode series without filling gaps."""
    return read_postcodes(signature, ANNUAL, (level, area, district, sector, population))


def find(signature, value):
    """Look for exact observed identifiers, keeping ambiguous compact searches."""
    key = normalize(value)
    match = re.fullmatch(r"([A-Z]{1,3})[A-Z0-9]{0,4}", key)
    if not match:
        return []
    return read_postcodes(signature, """
        SELECT DISTINCT level, area, district, sector
        FROM analytics.mv_postcode_annual
        WHERE area = %s AND CASE level
          WHEN 'area' THEN area WHEN 'district' THEN district
          ELSE replace(sector, ' ', '') END = %s
        ORDER BY level, area, district, sector
    """, (match[1], key))


def observations(rows, start, end):
    """Annotate growth only when two consecutive years have observed sales."""
    by_year = {row["sale_year"]: row for row in rows}
    result = []
    for year in range(start, end + 1):
        if year in by_year:
            row = dict(by_year[year])
            previous = by_year.get(year - 1, {})
            for basis in ("real", "nominal"):
                price = f"median_{basis}_gbp"
                row[f"{basis}_yoy_pct"] = growth(row[price], previous.get(price))
            result.append(row)
    return result, [year for year in range(start, end + 1) if year not in by_year]


def main():
    """Run an explicit local aggregate refresh."""
    parser = argparse.ArgumentParser(description=main.__doc__)
    parser.add_argument("--refresh", action="store_true", required=True)
    parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    refresh()


if __name__ == "__main__":
    main()
