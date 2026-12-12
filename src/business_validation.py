"""Independently check exported business reports against raw-file evidence.

Recompute growth in Decimal arithmetic, reconcile reporting populations and
check endpoint median evidence. Validation names discrepancies without changing
the reports, so a failed check remains available for diagnosis.
"""

import json
from collections import Counter
from decimal import Decimal, ROUND_HALF_UP

from .analysis import REPORT_DIR
from .historical import OUTPUT, write_json


def growth(current, previous):
    """Return four-decimal percentage growth, or None without a valid baseline.

    Growth is 100 * (current - previous) / previous: the earlier value is the
    denominator. Decimal avoids binary float errors, and ROUND_HALF_UP mirrors
    PostgreSQL numeric rounding. A missing value or zero baseline is undefined.
    """
    if current is None or previous is None or Decimal(previous) == 0:
        return None
    current_value = Decimal(current)
    previous_value = Decimal(previous)
    percentage_change = 100 * (current_value - previous_value) / previous_value
    return percentage_change.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)


def validate(reports, profile):
    """Return differences between aggregate report rows and the source profile.

    Checks cover each complete year in both A and ALL populations, reconcile
    grouped counts to national totals, independently verify endpoint medians
    and recompute growth. Rankings require at least 30 sales at both endpoints
    so sparse postcode groups cannot appear as well-supported comparisons.
    """
    differences = []
    national = {(row["sale_year"], row["population"]): row for row in reports["national"]}
    years = range(1995, 2026)
    expected_periods = set()
    for year in years:
        for population in ("A", "ALL"):
            expected_periods.add((year, population))
    if set(national) != expected_periods:
        return ["National reporting periods or populations differ"]
    for year in years:
        expected = profile["years"][str(year)]
        for population, expected_count in (("A", expected["categories"]["A"]),
                                           ("ALL", expected["counts"]["rows"])):
            row = national[year, population]
            if row["transaction_count"] != expected_count:
                differences.append(f"{year} {population} volume")
            if population == "ALL":
                nominal_median = Decimal(row["median_nominal_gbp"])
                source_median = Decimal(str(expected["median_price"]))
                if nominal_median != source_median:
                    differences.append(f"{year} combined nominal median")
            for measure in ("real", "nominal"):
                column = f"median_{measure}_gbp"
                base = national[1995, population]
                previous = national.get((year - 1, population), {})
                for field, comparator in ((f"{measure}_growth_pct", base),
                                          (f"{measure}_yoy_pct", previous)):
                    actual = None if row[field] is None else Decimal(row[field])
                    if actual != growth(row[column], comparator.get(column)):
                        differences.append(f"{year} {population} {field}")
    # Endpoint checks compare the cached rollup with independent transaction
    # queries; middle-rank price frequencies verify the median calculation too.
    if len(reports["check_national"]) != 4 or not all(row["exact_match"] for row in reports["check_national"]):
        differences.append("Cached endpoint verification")
    if len(reports["check_median"]) != 8:
        differences.append("Independent median groups")
    for row in reports["check_median"]:
        cache = national[row["sale_year"], row["population"]]
        column = "median_nominal_gbp" if row["metric"] == "nominal" else "median_real_gbp"
        if Decimal(row["median_gbp"]) != Decimal(cache[column]):
            differences.append(f"Independent median {row['sale_year']} {row['population']} {row['metric']}")
    # Each reporting level partitions the national population. Requiring the
    # expected period/population keys catches omitted groups as well as bad sums.
    for table in ("region", "country_type"):
        counts = Counter()
        for row in reports[table]:
            counts[row.get("reporting_level", table), row["sale_year"], row["population"]] += row["transaction_count"]
        for (level, year, population), count in counts.items():
            if count != national[year, population]["transaction_count"]:
                differences.append(f"{level} {year} {population} total")
        endpoints = (1995, 2021, 2025)
        full_level = "region" if table == "region" else "property_type"
        expected_groups = {(full_level, year, "A") for year in years}
        expected_groups.update((full_level, year, "ALL") for year in endpoints)
        if table == "country_type":
            expected_groups.update(("country", year, population) for year in endpoints
                                   for population in ("A", "ALL"))
        if set(counts) != expected_groups:
            differences.append(f"{table} reporting coverage")
    for row in reports["quality"]:
        count = profile["years"][str(row["sale_year"])]["categories"].get(row["ppd_category"], 0)
        if row["transaction_count"] != count:
            differences.append(f"{row['sale_year']} {row['ppd_category']} quality volume")
    for row in reports["country_type_growth"]:
        if (row["end_year"] != 2025 or row["start_year"] not in (1995, 2021)
                or row["low_volume"] != (min(row["start_count"], row["end_count"]) < 30)):
            differences.append(f"Endpoint support differs: {row['group_key']}")
        for measure in ("nominal", "real"):
            change = row[f"{measure}_growth_pct"]
            if (None if change is None else Decimal(change)) != growth(
                row[f"end_{measure}_gbp"], row[f"start_{measure}_gbp"]
            ):
                differences.append(f"Endpoint {measure} growth differs: {row['group_key']}")
    for row in reports["postcode"]:
        if row["row_kind"] != "group":
            continue
        ranked = row["high_rank"] is not None or row["low_rank"] is not None
        if ranked and (row["group_key"] is None or min(row["start_count"] or 0, row["end_count"] or 0) < 30):
            differences.append(f"Postcode ranking with insufficient evidence: {row['group_key']}")
        if row["real_growth_pct"] is not None and Decimal(row["real_growth_pct"]) != growth(
            row["end_real_gbp"], row["start_real_gbp"]
        ):
            differences.append(f"Postcode growth mismatch: {row['group_key']}")
    quality = {}
    for key in ("transaction_count", "missing_count", "unmatched_count"):
        quality[key] = sum(row[key] for row in reports["quality"])
    expected_quality = {
        "transaction_count": profile["total_rows"],
        "missing_count": sum(row["counts"].get("missing_postcode", 0)
                             for row in profile["years"].values()),
        "unmatched_count": sum(row["counts"].get("unmatched_postcode", 0)
                               for row in profile["years"].values()),
    }
    if quality != expected_quality:
        differences.append("Geography quality totals")
    return differences


def main():
    """Save validation differences before failing, leaving report evidence intact.

    This command reads exported files only and needs no database connection.
    The saved validation.json makes a failed run reviewable after the CLI exits.
    """
    names = ("national", "region", "country_type", "country_type_growth", "postcode",
             "quality", "check_national", "check_median")
    reports = {name: json.loads((REPORT_DIR / f"{name}.json").read_text(encoding="utf-8"))["rows"]
               for name in names}
    source = json.loads((OUTPUT / "profile.json").read_text(encoding="utf-8"))
    differences = validate(reports, source)
    write_json(REPORT_DIR / "validation.json", {"differences": differences})
    if differences:
        raise ValueError(f"Business analysis has validation differences: {differences}")
    print("Validated annual totals, endpoint medians, growth and reporting scopes.")


if __name__ == "__main__":
    main()
