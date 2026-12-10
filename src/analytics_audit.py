"""Measure ordinary analytical queries and verify the real reporting population."""

import json
from decimal import Decimal
from time import perf_counter

from .database import connect, verify_target
from .historical import OUTPUT, write_json

QUERIES = {
    "coverage": """
        SELECT year_status, COUNT(*), COUNT(sale_cpih), COUNT(DISTINCT reference_cpih),
               MIN(reference_cpih), COUNT(*) FILTER (WHERE ppd_category = 'B'),
               COUNT(*) FILTER (WHERE postcode_match_status = 'MISSING_POSTCODE'),
               COUNT(*) FILTER (WHERE postcode_match_status = 'UNMATCHED_POSTCODE'),
               COUNT(*) FILTER (WHERE country_name IS NULL)
        FROM analytics.vw_property_transactions GROUP BY year_status ORDER BY year_status
    """,
    "worked_example": """
        SELECT nominal_price_gbp, sale_cpih, reference_cpih, ROUND(real_price_gbp, 2)
        FROM analytics.vw_property_transactions
        WHERE source_key = 'price_paid/pp-2025.csv' AND source_row_number = 1
    """,
    "national_2025": """
        SELECT population, transaction_count, median_nominal_gbp, median_real_gbp
        FROM analytics.vw_annual_national WHERE sale_year = 2025 ORDER BY population
    """,
    "region_2025": """
        SELECT SUM(transaction_count), COUNT(*)
        FROM analytics.vw_annual_region WHERE sale_year = 2025 AND population = 'A'
    """,
    "sector_2025": """
        SELECT SUM(transaction_count), COUNT(*), COUNT(*) FILTER (WHERE low_volume),
               COUNT(median_real_gbp)
        FROM analytics.vw_annual_postcode_sector WHERE sale_year = 2025 AND population = 'A'
    """,
    "long_term_region": """
        SELECT group_name, start_count, end_count, real_growth_pct, real_rank
        FROM analytics.long_term_growth(1995, 2025, 'region', 'A') ORDER BY real_rank NULLS LAST, group_name
    """,
    "national_all_years": """
        SELECT SUM(transaction_count), COUNT(*), MIN(sale_year), MAX(sale_year),
               COUNT(median_real_gbp)
        FROM analytics.vw_annual_national WHERE year_status = 'COMPLETE' AND population = 'ALL'
    """,
}


def measure(connection, query):
    """Run a query and retain elapsed time and actual results."""
    started = perf_counter()
    rows = connection.execute(query).fetchall()
    return {"seconds": round(perf_counter() - started, 2), "rows": rows}


def main():
    """Use read-only PostgreSQL queries for evidence and real execution plans."""
    report = {}
    with connect() as connection:
        connection.execute("SET TRANSACTION READ ONLY")
        verify_target(connection)
        for label, query in QUERIES.items():
            report[label] = measure(connection, query)
            print(label, report[label]["seconds"], report[label]["rows"], flush=True)
        for label in ("national_2025", "sector_2025", "long_term_region"):
            plan, = connection.execute(
                "EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + QUERIES[label]
            ).fetchone()
            report[label]["plan"] = plan[0]
            print(label, "EXPLAIN ANALYZE ms", plan[0]["Execution Time"], flush=True)
        selected = connection.execute("""
            SELECT COUNT(*), COUNT(DISTINCT sale_year)
            FROM analytics.vw_approved_property_sources WHERE year_status = 'COMPLETE'
        """).fetchone()
        report["selected_complete_files_years"] = selected
    destination = OUTPUT / "analytics_audit.json"
    write_json(destination, json.loads(json.dumps(report, default=str)))
    complete = [row for row in report["coverage"]["rows"] if row[0] == "COMPLETE"]
    expected = ("COMPLETE", 31_258_759, 31_258_759, 1, Decimal("140.8"),
                1_798_134, 50_246, 1_377, 51_623)
    if (complete != [expected] or selected != (37, 31)
            or report["worked_example"]["rows"] != [(635000, Decimal("138.0"),
                                                     Decimal("140.8"), Decimal("647884.06"))]
            or report["national_all_years"]["rows"] != [(31_258_759, 31, 1995, 2025, 31)]
            or report["national_2025"]["rows"][1][1:3] != (1_004_363, Decimal("285000"))
            or any(report[label]["rows"][0][0] != 831_521 for label in ("region_2025", "sector_2025"))):
        raise ValueError(f"Analytical results failed reconciliation; evidence retained at {destination}")


if __name__ == "__main__":
    main()
