"""Extend the initial load with checksum-approved historical reporting years.

A year may consist of one whole file or two split files. Each complete bundle
is staged, promoted and reconciled in one transaction, so a failed split cannot
leave half a year loaded. JSON receipts record committed, verified and failed
attempts outside the database without changing the frozen profiling evidence.
"""

import argparse
import csv
import json
import logging
from collections import Counter
from pathlib import Path
from shutil import disk_usage
from time import perf_counter
from zipfile import BadZipFile, ZipFile

import psycopg

from .clean import POSTCODE_FIELDS, PROPERTY_FIELDS, monthly_cpih, property_values
from .config import CPIH, POSTCODES, PROPERTY_2025
from .database import ROOT, ConfigurationError, connect, verify_catalog, verify_target
from .historical import END_YEAR, OUTPUT, PLAN, START_YEAR, selected_inputs, verified_file, write_json
from .load import source_rows, stage
from .profile import postcode_rows

LOG = logging.getLogger(__name__)
RECEIPTS = OUTPUT / "ingestion"
RESERVE = 25_000_000_000
BYTES_PER_ROW = 520


def checked_inputs():
    """Return inputs by year, source profiles and the verified acquisition manifest.

    Profiling and loading must select identical checksums; otherwise matching
    totals could misleadingly compare different revisions of the same filename.
    """
    plan = json.loads(PLAN.read_text(encoding="utf-8"))
    evidence = json.loads((OUTPUT / "profile.json").read_text(encoding="utf-8"))
    sources, manifest = selected_inputs(plan)
    if evidence["snapshots"] != {source.path: manifest[source.path]["sha256"] for source in sources}:
        raise ValueError("Historical profiling evidence and manifest select different snapshots")
    inputs = {}
    for source in sources:
        path = verified_file(source, manifest)
        inputs.setdefault(int(source.release), []).append((source, path, manifest[source.path]))
    return inputs, evidence, manifest


def check_storage(connection, pending_rows):
    """Return free bytes, or reject a load without the estimated storage headroom.

    The estimate includes a fixed reserve plus per-row space because staging,
    facts, indexes, write-ahead logs and sorting can coexist during a load.
    """
    directory, = connection.execute("SELECT current_setting('data_directory')").fetchone()
    path = Path(directory)
    # The PostgreSQL service directory itself can be inaccessible to the client user.
    free = disk_usage(path.anchor or path).free
    required = RESERVE + pending_rows * BYTES_PER_ROW
    if free < required:
        raise ValueError(f"PostgreSQL volume has {free:,} bytes free; need {required:,}")
    return free


def registry(connection):
    """Map (dataset, path, checksum) identities to this database's source IDs.

    Numeric IDs can differ between installations; source identity must remain
    tied to the publisher snapshot rather than an incidental sequence value.
    """
    rows = connection.execute("""
        SELECT dataset, source_key, sha256, source_file_id
        FROM core.source_file
    """).fetchall()
    return {(dataset, key, checksum): identifier for dataset, key, checksum, identifier in rows}


def reference_ids(connection, known, manifest):
    """Return geography/CPIH IDs after independently checking their source counts.

    Historical years reuse one pinned pair of lookup releases for comparable
    joins. Fresh source measurements allow later approved releases to contain
    more rows, while the project's March 2026 CPIH reference stays fixed.
    """
    geo = known["ONSPD", POSTCODES.path, manifest[POSTCODES.path]["sha256"]]
    cpih = known["CPIH_L522", CPIH.path, manifest[CPIH.path]["sha256"]]
    monthly, _ = monthly_cpih(source_rows(verified_file(CPIH, manifest), ["label", "value"]))
    # Called once before the year loop. Measure this checksum-pinned release rather
    # than assuming the original team's number of postcodes or CPIH observations.
    with ZipFile(verified_file(POSTCODES, manifest)) as archive, postcode_rows(archive) as stream:
        rows = csv.reader(stream, strict=True)
        if next(rows, None) != POSTCODE_FIELDS:
            raise ValueError("Unexpected national postcode CSV header")
        postcode_count = 0
        for row in rows:
            if len(row) != len(POSTCODE_FIELDS):
                raise ValueError("Unexpected national postcode CSV record width")
            postcode_count += 1
    if not postcode_count:
        raise ValueError("The pinned postcode source is empty")
    counts = connection.execute("""
        SELECT (SELECT COUNT(*) FROM core.dim_geography WHERE source_file_id = %s),
               (SELECT COUNT(*) FROM core.dim_inflation WHERE source_file_id = %s),
               (SELECT index_value FROM core.dim_inflation
                WHERE source_file_id = %s AND month_start = DATE '2026-03-01'),
               (SELECT COUNT(*) FROM core.dim_property_type)
    """, (geo, cpih, cpih)).fetchone()
    if counts[:2] != (postcode_count, len(monthly)) or str(counts[2]) != "140.8" or counts[3] != 5:
        raise ValueError("The pinned lookup snapshots are incomplete or inconsistent")
    return geo, cpih


def check_registry(known, inputs, manifest):
    """Reject unapproved snapshots and require the already loaded 2025 baseline.

    A whole-year file and its split equivalents must not both enter the source
    selection, because both would count the same reporting year again.
    """
    allowed = set()
    for year_inputs in inputs.values():
        for source, _, entry in year_inputs:
            allowed.add(("PRICE_PAID", source.path, entry["sha256"]))
    allowed.update((kind, source.path, manifest[source.path]["sha256"])
                   for kind, source in (("ONSPD", POSTCODES), ("CPIH_L522", CPIH)))
    if known.keys() - allowed:
        raise ValueError("Database contains snapshots outside the approved selection")
    if ("PRICE_PAID", PROPERTY_2025.path, manifest[PROPERTY_2025.path]["sha256"]) not in known:
        raise ValueError("The original 2025 snapshot is missing")


def compare_metrics(actual, expected, file_counts):
    """Reject differences between loaded metrics and independent source profiles.

    Year totals alone can hide a missing split balanced by extra rows elsewhere.
    file_counts therefore also compares source, staging and fact counts for each
    selected file. Lookup IDs are checked as well as successful join counts.
    """
    counts = expected["counts"]
    comparison = {
        "source_rows": counts["rows"], "staging_rows": counts["rows"],
        "core_rows": counts["rows"], "matched": counts.get("matched_postcode", 0),
        "missing": counts.get("missing_postcode", 0), "unmatched": counts.get("unmatched_postcode", 0),
        "cpih_matches": counts.get("matched_inflation", 0), "wrong_lookup": 0,
        "category_a": expected["categories"].get("A", 0), "category_b": expected["categories"].get("B", 0),
        "min_date": expected["min_date"], "max_date": expected["max_date"],
        "min_price": expected["min_price"], "max_price": expected["max_price"],
    }
    differences = {}
    for key, expected_value in comparison.items():
        actual_value = actual.get(key)
        if actual_value != expected_value:
            differences[key] = (expected_value, actual_value)
    if differences or any(
        staged != expected_rows or facts != expected_rows
        for expected_rows, staged, facts in file_counts
    ):
        raise ValueError(f"Year reconciliation failed. Expected and actual: {differences}; "
                         f"per-file (source, staging, facts): {file_counts}")


def measure_year(connection, ids, geo, cpih, expected, expected_files):
    """Return metrics for source IDs after checking year and per-file reconciliation.

    geo and cpih identify the approved lookup releases. Missing groups count as
    zero so a completely absent split cannot disappear from the comparison.
    """
    stage_counts = dict(connection.execute("""
        SELECT source_file_id, COUNT(*) FROM staging.price_paid
        WHERE source_file_id = ANY(%s) GROUP BY source_file_id
    """, (ids,)).fetchall())
    facts = connection.execute("""
        SELECT source_file_id, COUNT(*),
               COUNT(*) FILTER (WHERE postcode_match_status = 'MATCHED'),
               COUNT(*) FILTER (WHERE postcode_match_status = 'MISSING_POSTCODE'),
               COUNT(*) FILTER (WHERE postcode_match_status = 'UNMATCHED_POSTCODE'),
               COUNT(*) FILTER (WHERE inflation_source_file_id = %s),
               COUNT(*) FILTER (WHERE geography_source_file_id <> %s),
               COUNT(*) FILTER (WHERE ppd_category = 'A'), COUNT(*) FILTER (WHERE ppd_category = 'B'),
               MIN(transfer_date), MAX(transfer_date), MIN(price_gbp), MAX(price_gbp)
        FROM core.fact_transactions WHERE source_file_id = ANY(%s)
        GROUP BY source_file_id
    """, (cpih, geo, ids)).fetchall()
    metrics = {"source_rows": expected["counts"]["rows"], "staging_rows": sum(stage_counts.values())}
    for index, key in enumerate(("core_rows", "matched", "missing", "unmatched", "cpih_matches",
                                 "wrong_lookup", "category_a", "category_b"), 1):
        metrics[key] = sum(row[index] for row in facts)
    if facts:
        metrics.update(min_date=min(row[9] for row in facts).isoformat(),
                       max_date=max(row[10] for row in facts).isoformat(),
                       min_price=min(row[11] for row in facts), max_price=max(row[12] for row in facts))
    fact_counts = {row[0]: row[1] for row in facts}
    per_file = []
    for identifier, expected_count in zip(ids, expected_files):
        per_file.append((expected_count, stage_counts.get(identifier, 0),
                         fact_counts.get(identifier, 0)))
    compare_metrics(metrics, expected, per_file)
    return metrics


def year_load(connection, year, inputs, expected, file_evidence, geo, cpih, *, verify=False, tune=False):
    """Return (metrics, source IDs, replay) within the caller's year transaction.

    Both split files must already exist or both be absent. Replays reconcile
    without copying, and 2025 is verification-only to preserve the initial load.
    Optional tuning is transaction-local, so it cannot alter later sessions.
    """
    connection.execute("SELECT pg_advisory_xact_lock(313426899)")
    known = registry(connection)
    keys = [("PRICE_PAID", source.path, entry["sha256"]) for source, _, entry in inputs]
    existing = [key for key in keys if key in known]
    if existing and len(existing) != len(keys):
        raise ValueError("Only some files for this reporting year are registered")
    if (verify or year == END_YEAR) and not existing:
        raise ValueError("Expected a committed year to verify")
    replay = bool(existing)
    if not replay:
        check_storage(connection, expected["counts"]["rows"])
        connection.execute("SET LOCAL work_mem = '96MB'")
        if tune:
            connection.execute("SET LOCAL wal_compression = 'lz4'")
        for key, (_, _, entry) in zip(keys, inputs):
            known[key], = connection.execute("""
                INSERT INTO core.source_file
                  (dataset, source_key, release_label, source_url, sha256, size_bytes, downloaded_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING source_file_id
            """, (*key[:2], str(year), entry["source_url"], key[2],
                  entry["size_bytes"], entry["downloaded_at"])).fetchone()
    ids = [known[key] for key in keys]
    expected_files = [file_evidence[path.name]["counts"]["rows"] for _, path, _ in inputs]
    if not replay:
        for identifier, expected_rows, (_, path, _) in zip(ids, expected_files, inputs):
            sent = stage(connection, "price_paid", PROPERTY_FIELDS, identifier,
                         source_rows(path, PROPERTY_FIELDS, validate=property_values))
            if sent != expected_rows:
                raise ValueError(f"Source row count changed for {path.name}")
        if tune:
            # Prefer the file-ID index plan as the staging table grows.
            connection.execute("SET LOCAL enable_seqscan = off")
        for identifier in ids:
            LOG.info("Promoting %s source file ID %s", year, identifier)
            connection.execute((ROOT / "sql/dml/promote_transactions.sql").read_text(encoding="utf-8"),
                               {"property_id": identifier, "postcode_id": geo, "cpih_id": cpih})
    metrics = measure_year(connection, ids, geo, cpih, expected, expected_files)
    return metrics, ids, replay


def run_year(connection, year, inputs, evidence, geo, cpih, *, verify=False, tune=False):
    """Return a year's result and write a receipt after its transaction finishes.

    Failure receipts survive rollback for diagnosis. Success receipts are only
    written after commit, so a receipt cannot claim an uncommitted load succeeded.
    Earlier years remain committed if a later year's independent transaction fails.
    """
    started = perf_counter()
    files = [path.name for _, path, _ in inputs]
    try:
        with connection.transaction():
            metrics, ids, replay = year_load(
                connection, year, inputs, evidence["years"][str(year)], evidence["files"],
                geo, cpih, verify=verify, tune=tune,
            )
    except (ValueError, OSError, csv.Error, psycopg.Error) as error:
        write_json(RECEIPTS / f"{year}-last-failure.json", {
            "year": year, "files": files, "status": "rolled_back",
            "elapsed_seconds": round(perf_counter() - started, 2),
            "error": error.diag.message_primary if isinstance(error, psycopg.Error) else str(error),
        })
        raise
    result = {"year": year, "files": files, "source_file_ids": ids,
              "status": "verified" if replay else "committed",
              "elapsed_seconds": round(perf_counter() - started, 2), **metrics}
    suffix = "-verified" if replay else ""
    write_json(RECEIPTS / f"{year}{suffix}.json", result)
    LOG.info("%s %s: %s rows in %.2fs", year, result["status"], f"{metrics['core_rows']:,}",
             result["elapsed_seconds"])
    return result


def requested_years(args):
    """Return inclusive years from the CLI's all, single-year or range selection.

    Rejecting reversed or out-of-window ranges prevents silently loading a
    different period from the frozen historical plan.
    """
    if args.all:
        start, end = START_YEAR, END_YEAR
    elif args.year is not None:
        start = end = args.year
    else:
        start, end = args.years
    if not START_YEAR <= start <= end <= END_YEAR:
        raise ValueError("Choose years in ascending order within 1995–2025")
    return list(range(start, end + 1))


def main():
    """Preflight selected years, then load or verify each with its own transaction.

    Autocommit keeps preflight queries outside the explicit year transactions.
    This makes each year the recovery boundary while preserving completed work.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    selection = parser.add_mutually_exclusive_group(required=True)
    selection.add_argument("--year", type=int)
    selection.add_argument("--range", dest="years", nargs=2, type=int, metavar=("START", "END"))
    selection.add_argument("--all", action="store_true")
    parser.add_argument("--verify", action="store_true", help="reconcile existing years without loading")
    parser.add_argument("--tune", action="store_true",
                        help="use transaction-local LZ4 WAL compression and prefer indexed staging scans")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    started = perf_counter()
    try:
        years = requested_years(args)
        inputs, evidence, manifest = checked_inputs()
        with connect() as connection:
            connection.autocommit = True
            verify_target(connection)
            verify_catalog(connection)
            known = registry(connection)
            check_registry(known, inputs, manifest)
            geo, cpih = reference_ids(connection, known, manifest)
            pending = 0
            if not args.verify:
                for year in years:
                    already_loaded = all(
                        ("PRICE_PAID", source.path, entry["sha256"]) in known
                        for source, _, entry in inputs[year]
                    )
                    if not already_loaded:
                        pending += evidence["years"][str(year)]["counts"]["rows"]
            before, = connection.execute("SELECT pg_database_size(current_database())").fetchone()
            LOG.info("Preflight: %s database bytes, %s free bytes, %s pending rows",
                     f"{before:,}", f"{check_storage(connection, pending):,}", f"{pending:,}")
            results = []
            for year in years:
                result = run_year(connection, year, inputs[year], evidence, geo, cpih,
                                  verify=args.verify, tune=args.tune)
                results.append(result)
            after, = connection.execute("SELECT pg_database_size(current_database())").fetchone()
        write_json(RECEIPTS / f"run-{years[0]}-{years[-1]}{'-verify' if args.verify else ''}.json", {
            "before_bytes": before, "after_bytes": after,
            "elapsed_seconds": round(perf_counter() - started, 2), "years": results,
        })
    except (ConfigurationError, ValueError, OSError, KeyError, csv.Error, BadZipFile, psycopg.Error) as error:
        message = error.diag.message_primary if isinstance(error, psycopg.Error) else str(error)
        LOG.error("Historical ingestion stopped: %s", message)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
