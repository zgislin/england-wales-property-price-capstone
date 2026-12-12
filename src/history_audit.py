"""Independently audit loaded history against checksum-pinned source profiles.

The checked-in DBeaver queries measure coverage, medians, lineage and joins.
This module compares their results to raw-file evidence and writes a timed JSON
report. A read-only database transaction keeps verification from repairing the
very data it is meant to inspect.
"""

import csv
import json
from decimal import Decimal
from time import perf_counter
from zipfile import ZipFile

from .clean import POSTCODE_FIELDS, monthly_cpih
from .config import CPIH, POSTCODES, RAW_DIR
from .database import ROOT, connect, verify_target
from .historical import OUTPUT, read_manifest, verified_file, write_json
from .profile import postcode_rows

LABELS = (
    "coverage", "years", "annual_median", "postcode_status", "lookup_joins", "categories",
    "duplicate_source_positions", "duplicate_uuid_groups", "snapshot_registry",
    "lookup_tables", "country_property_type_2025",
    "database_size", "tables", "indexes",
)


def reference_counts(manifest):
    """Return expected lookup sizes measured from verified CPIH and postcode files.

    Measuring the release avoids treating an earlier release's row count as a
    permanent constant. CPIH counts include monthly observations, not metadata.
    """
    with verified_file(CPIH, manifest).open(encoding="utf-8-sig", newline="") as stream:
        monthly, _ = monthly_cpih(csv.reader(stream, strict=True))
    with ZipFile(verified_file(POSTCODES, manifest)) as archive, postcode_rows(archive) as stream:
        rows = csv.reader(stream, strict=True)
        if next(rows) != POSTCODE_FIELDS:
            raise ValueError("Unexpected national postcode CSV header")
        postcodes = sum(1 for _ in rows)
    return {"postcode_rows": postcodes, "cpih_rows": len(monthly), "property_types": 5}


def audit_differences(report, evidence, manifest, lookups):
    """Return failed check names by comparing SQL results with source evidence.

    evidence holds independent yearly profiles; manifest pins reference files;
    lookups contains raw reference counts. Decimal comparisons preserve exact
    median values, including half-pound medians from an even-sized population.
    """
    def rows(label):
        """Read the result rows of one audit query."""
        return report[label]["rows"]

    total = evidence["total_rows"]
    years = evidence["years"]
    expected_geo = sum(item["counts"].get("matched_postcode", 0) for item in years.values())
    statuses = {row["postcode_match_status"]: row["transactions"] for row in rows("postcode_status")}
    expected_statuses = {}
    for status, profile_key in (("MATCHED", "matched_postcode"),
                                ("MISSING_POSTCODE", "missing_postcode"),
                                ("UNMATCHED_POSTCODE", "unmatched_postcode")):
        expected_statuses[status] = sum(
            item["counts"].get(profile_key, 0) for item in years.values()
        )
    snapshots = {("PRICE_PAID", path, digest) for path, digest in evidence["snapshots"].items()}
    snapshots.update((kind, snapshot.path, manifest[snapshot.path]["sha256"])
                     for kind, snapshot in (("ONSPD", POSTCODES), ("CPIH_L522", CPIH)))

    # Compare the same named measures on both sides; positional tuples would
    # make it easy to accidentally compare a date to the wrong price bound.
    actual_years = {}
    for row in rows("years"):
        actual_years[str(row["year"])] = {
            "count": row["transactions"], "first_date": row["earliest_date"],
            "last_date": row["latest_date"], "minimum_price": row["lowest_price"],
            "maximum_price": row["highest_price"],
        }
    expected_years = {}
    for year, item in years.items():
        expected_years[year] = {
            "count": item["counts"]["rows"], "first_date": item["min_date"],
            "last_date": item["max_date"], "minimum_price": item["min_price"],
            "maximum_price": item["max_price"],
        }
    actual_medians = {str(row["year"]): Decimal(row["median_price"])
                      for row in rows("annual_median")}
    expected_medians = {year: Decimal(str(item["median_price"])) for year, item in years.items()}
    expected_categories = {
        code: sum(item["categories"].get(code, 0) for item in years.values())
        for code in ("A", "B")
    }
    checks = {
        "coverage": rows("coverage")[0]["transactions"] == total,
        "annual_ranges_and_counts": actual_years == expected_years,
        "annual_medians": actual_medians == expected_medians,
        "postcode_status": statuses == expected_statuses,
        "lookup_joins": all(rows("lookup_joins")[0][key] == count for key, count in (
            ("joined_rows", total), ("monthly_matches", total), ("postcode_matches", expected_geo))),
        "categories": {row["ppd_category"]: row["transactions"] for row in rows("categories")}
        == expected_categories,
        "duplicate_source_positions": not rows("duplicate_source_positions"),
        "duplicate_uuid_groups": rows("duplicate_uuid_groups")[0]["duplicate_uuid_groups"] == 0,
        "snapshot_registry": {
            (row["dataset"], row["source_key"], row["sha256"]) for row in rows("snapshot_registry")
        } == snapshots,
        "lookup_tables": rows("lookup_tables")[0] == {
            "staged_property_rows": total, **lookups,
        },
    }
    return [name for name, passed in checks.items() if not passed]


def main():
    """Save timed read-only measurements, then fail if source evidence disagrees.

    Retaining the report before raising an error leaves concrete evidence for
    diagnosis. The script delimiters are a contract of this controlled SQL file,
    rather than a general-purpose SQL parsing strategy.
    """
    script = (ROOT / "sql/dql/verify_history.sql").read_text(encoding="utf-8-sig")
    # This controlled script contains one simple read-only statement per delimiter.
    statements = [statement.strip() for statement in script.strip().split(";") if statement.strip()]
    if len(statements) != len(LABELS) + 2:
        raise ValueError("Unexpected structure in the historical SQL verification script")
    report = {}
    with connect() as connection:
        connection.execute("SET TRANSACTION READ ONLY")
        verify_target(connection)
        for name, statement in zip(LABELS, statements[1:-1]):
            started = perf_counter()
            cursor = connection.execute(statement)
            columns = [column.name for column in cursor.description]
            rows = [dict(zip(columns, row)) for row in cursor.fetchall()]
            report[name] = {
                "seconds": round(perf_counter() - started, 2),
                "rows": json.loads(json.dumps(rows, default=str)),
            }
            print(f"{name}: {len(rows)} rows in {report[name]['seconds']:.2f}s", flush=True)
    evidence = json.loads((OUTPUT / "profile.json").read_text(encoding="utf-8"))
    manifest = read_manifest(RAW_DIR)
    report["differences"] = audit_differences(report, evidence, manifest, reference_counts(manifest))
    write_json(OUTPUT / "ingestion" / "audit.json", report)
    if report["differences"]:
        raise ValueError(f"Independent database audit disagrees with source: {report['differences']}")


if __name__ == "__main__":
    main()
