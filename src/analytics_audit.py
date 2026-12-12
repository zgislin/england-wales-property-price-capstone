"""Check reporting views against independent profiles and exact CPIH arithmetic.

Read-only queries measure complete-year coverage, category populations and
geography rollups. A raw-file worked example verifies the inflation direction
and rounding, while saved execution plans describe the cost of representative
queries. Audit evidence is written even when a comparison fails.
"""

import csv
import json
from decimal import Decimal, ROUND_HALF_UP
from time import perf_counter

from .config import CPIH, PROPERTY_2025, RAW_DIR
from .database import connect, verify_target
from .historical import OUTPUT, read_manifest, verified_file, write_json
from .profile import profile_cpih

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
    """Return elapsed client seconds and fetched rows for one read-only query.

    Keeping actual rows alongside timings makes a fast but incorrect reporting
    query visible; the caller establishes the read-only transaction.
    """
    started = perf_counter()
    rows = connection.execute(query).fetchall()
    return {"seconds": round(perf_counter() - started, 2), "rows": rows}


def audit_differences(report, profile, monthly, example):
    """Return failed checks against source profiles and a raw transaction example.

    monthly supplies exact Decimal index observations; example is the first
    approved 2025 CSV record. Multiplying nominal price by reference/sale CPIH
    expresses the sale in March 2026 pounds. Decimal ROUND_HALF_UP matches SQL's
    monetary rounding without introducing binary floating-point approximations.
    """
    years = profile["years"]
    total = profile["total_rows"]
    counts = [year["counts"] for year in years.values()]
    missing = sum(count.get("missing_postcode", 0) for count in counts)
    unmatched = sum(count.get("unmatched_postcode", 0) for count in counts)
    reference, = monthly["2026-03"]
    price = Decimal(example[1])
    sale_cpih, = monthly[example[2][:7]]
    # Multiply before dividing, matching the SQL numeric expression exactly.
    # Reusing a rounded/intermediate factor could change a boundary penny.
    real_price = (price * reference / sale_cpih).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    expected_coverage = (
        "COMPLETE", total, sum(count.get("matched_inflation", 0) for count in counts), 1,
        reference, sum(year["categories"].get("B", 0) for year in years.values()),
        missing, unmatched, missing + unmatched,
    )
    latest = years["2025"]
    annual = {row[0]: row for row in report["national_2025"]["rows"]}
    checks = {
        "complete_coverage": [row for row in report["coverage"]["rows"] if row[0] == "COMPLETE"]
        == [expected_coverage],
        "selected_files_years": tuple(report["selected_complete_files_years"])
        == (len(profile["snapshots"]), len(years)),
        "worked_example": report["worked_example"]["rows"]
        == [(price, sale_cpih, reference, real_price)],
        "national_all_years": report["national_all_years"]["rows"]
        == [(total, len(years), min(map(int, years)), max(map(int, years)), len(years))],
        "national_2025": set(annual) == {"A", "ALL"}
        and annual["A"][1] == latest["categories"].get("A", 0)
        and annual["ALL"][1:3] == (latest["counts"]["rows"], Decimal(str(latest["median_price"]))),
        "region_2025": report["region_2025"]["rows"][0][0] == latest["categories"].get("A", 0),
        "sector_2025": report["sector_2025"]["rows"][0][0] == latest["categories"].get("A", 0),
    }
    return [name for name, passed in checks.items() if not passed]


def main():
    """Collect read-only measurements/plans and save the reconciled audit report.

    EXPLAIN ANALYZE actually runs these SELECTs, so both ordinary measurements
    and plan collection share the explicit read-only transaction. The source
    example must match the same checksum used by the historical profile.
    """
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
    profile = json.loads((OUTPUT / "profile.json").read_text(encoding="utf-8"))
    manifest = read_manifest(RAW_DIR)
    _, monthly = profile_cpih(verified_file(CPIH, manifest))
    if profile["snapshots"][PROPERTY_2025.path] != manifest[PROPERTY_2025.path]["sha256"]:
        raise ValueError("The analytical audit source differs from the independent historical profile")
    with verified_file(PROPERTY_2025, manifest).open(encoding="utf-8-sig", newline="") as stream:
        example = next(csv.reader(stream, strict=True))
    report["differences"] = audit_differences(report, profile, monthly, example)
    destination = OUTPUT / "analytics_audit.json"
    write_json(destination, json.loads(json.dumps(report, default=str)))
    if report["differences"]:
        raise ValueError(f"Analytical results failed reconciliation: {report['differences']}; "
                         f"evidence retained at {destination}")


if __name__ == "__main__":
    main()
