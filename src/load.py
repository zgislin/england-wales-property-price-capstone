"""Load the initial property, CPIH and postcode snapshots as one atomic unit.

Verified CSV values enter staging with file/row lineage, then SQL promotes them
into dimensions and transaction facts. Reconciliation runs before commit; an
exact repeat verifies existing rows rather than inserting the same sales again.
Large property and postcode files are streamed to keep memory use bounded.
"""

import csv
import json
import logging
from collections import Counter
from datetime import date
from decimal import InvalidOperation
from pathlib import Path
from time import perf_counter
from zipfile import BadZipFile, ZipFile

import psycopg
from psycopg import sql

from .clean import (
    POSTCODE_FIELDS, PROPERTY_FIELDS, PostcodeCleaner, geography_lookups,
    monthly_cpih, property_values,
)
from .config import CPIH, POSTCODES, PROPERTY_2025, RAW_DIR
from .database import ROOT, ConfigurationError, connect, verify_catalog, verify_target
from .ingest import fingerprint
from .profile import POSTCODE_MEMBER

LOG = logging.getLogger(__name__)
SOURCES = {"PRICE_PAID": PROPERTY_2025, "CPIH_L522": CPIH, "ONSPD": POSTCODES}
PROPERTY_TYPES = {
    "D": "Detached", "S": "Semi-detached", "T": "Terraced",
    "F": "Flat/maisonette", "O": "Other",
}


def verified_inputs(raw_dir):
    """Return the manifest and national postcode path after checking their identity.

    URL, size and checksum checks tie ingestion to the acquired snapshots. The
    extracted CSV must also remain inside the postcode directory and match its
    recorded checksum; verifying only its parent ZIP would not establish that.
    """
    manifest = json.loads((raw_dir / "manifest.json").read_text(encoding="utf-8"))
    for source in SOURCES.values():
        entry = manifest[source.path]
        path = raw_dir / source.path
        if (entry["source_url"] != source.url or path.stat().st_size != entry["size_bytes"]
                or fingerprint(path) != entry["sha256"]):
            raise ValueError(f"Manifest verification failed for {source.path}")
        LOG.info("Verified %s", source.path)
    members = manifest[POSTCODES.path]["extracted"]
    candidates = [name for name in members if name.endswith("/" + POSTCODE_MEMBER)]
    if len(candidates) != 1:
        raise ValueError("Expected one national postcode CSV in the acquisition manifest")
    member = candidates[0]
    path = (raw_dir / member).resolve()
    if not path.is_relative_to((raw_dir / "postcodes").resolve()) or fingerprint(path) != members[member]:
        raise ValueError("Extracted national postcode CSV failed manifest verification")
    return manifest, path


def source_rows(path, fields, *, header=False, validate=None):
    """Yield original CSV rows after width, optional header and value checks.

    Validation does not replace source text: staging preserves what arrived.
    Record numbers exclude a header and identify logical CSV records, allowing
    a failed load to be traced even when a quoted field contains a newline.
    """
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream, strict=True)
        if header and next(reader, None) != list(fields):
            raise ValueError(f"Unexpected header in {path.name}")
        for number, row in enumerate(reader, 1):
            if len(row) != len(fields):
                raise ValueError(f"{path.name} record {number}: expected {len(fields)} fields")
            if validate:
                try:
                    validate(row)
                except (ValueError, InvalidOperation) as error:
                    raise ValueError(f"{path.name} record {number}: {error}") from error
            yield row


def copy_rows(connection, schema, table, columns, rows):
    """Stream an iterable through PostgreSQL COPY and return the sent row count.

    COPY avoids a separate INSERT round trip per record, and accepting an
    iterable avoids collecting a national file in memory. SQL identifiers are
    quoted separately from values; the caller's transaction controls rollback.
    """
    command = sql.SQL("COPY {} ({}) FROM STDIN").format(
        sql.Identifier(schema, table), sql.SQL(", ").join(map(sql.Identifier, columns))
    )
    count = 0
    with connection.cursor() as cursor, cursor.copy(command) as writer:
        for count, row in enumerate(rows, 1):
            writer.write_row(row)
            if count % 250_000 == 0:
                LOG.info("Sent %s rows to %s.%s", f"{count:,}", schema, table)
    LOG.info("Copied %s rows to %s.%s", f"{count:,}", schema, table)
    return count


def stage(connection, table, fields, file_id, rows):
    """COPY raw values with their file ID and one-based source record number.

    This lineage distinguishes the same sale appearing in different snapshots
    and makes staging-to-fact reconciliation possible without guessing by UUID.
    """
    columns = ["source_file_id", "source_row_number", *fields]
    rows_with_lineage = ((file_id, number, *row) for number, row in enumerate(rows, 1))
    return copy_rows(connection, "staging", table, columns, rows_with_lineage)


def select_snapshots(connection, manifest, cpih_release):
    """Return dataset-to-ID mappings and whether the exact initial set exists.

    A checksum is part of source identity: a revised file at the same path is
    not an idempotent replay. Partial or different sets fail before COPY so a
    new release cannot silently mix with already loaded reference data.
    """
    existing = connection.execute("""
        SELECT dataset, source_key, sha256, source_file_id FROM core.source_file
    """).fetchall()
    chosen = {(dataset, source.path, manifest[source.path]["sha256"])
              for dataset, source in SOURCES.items()}
    if existing:
        if {tuple(row[:3]) for row in existing} != chosen:
            raise ValueError("Database contains a different or partial snapshot set. Review before loading.")
        return {dataset: identifier for dataset, _, _, identifier in existing}, True
    ids = {}
    for dataset, source in SOURCES.items():
        entry = manifest[source.path]
        ids[dataset], = connection.execute("""
            INSERT INTO core.source_file
                (dataset, source_key, release_label, source_url, sha256, size_bytes, downloaded_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            RETURNING source_file_id
        """, (dataset, source.path, cpih_release if source == CPIH else source.release,
              entry["source_url"], entry["sha256"], entry["size_bytes"], entry["downloaded_at"])).fetchone()
    return ids, False


def reconcile(connection, ids, monthly):
    """Return load metrics, rejecting lost rows or mismatched reference releases.

    Counts check source/staging/fact preservation; exact month and property-type
    comparisons also catch altered lookup values. Missing postcode matches are
    reported rather than discarded, while every transaction must match CPIH.
    The discrete median here is a load diagnostic; reporting views separately
    calculate the midpoint median used for business analysis.
    """
    property_id = ids["PRICE_PAID"]
    cpih_id = ids["CPIH_L522"]
    postcode_id = ids["ONSPD"]
    result = {"staging": {}}
    for table, identifier in (("price_paid", property_id), ("cpih", cpih_id),
                              ("postcode_directory", postcode_id)):
        query = sql.SQL("SELECT COUNT(*) FROM {} WHERE source_file_id = %s").format(
            sql.Identifier("staging", table)
        )
        result["staging"][table], = connection.execute(query, (identifier,)).fetchone()
    result["postcodes"], result["terminated_postcodes"] = connection.execute("""
        SELECT COUNT(*), COUNT(termination_month)
        FROM core.dim_geography WHERE source_file_id = %s
    """, (postcode_id,)).fetchone()
    saved_months = dict(connection.execute("""
        SELECT month_start, index_value FROM core.dim_inflation WHERE source_file_id = %s
    """, (cpih_id,)).fetchall())
    result["cpih_months"] = len(saved_months)
    result["march_2026_index"] = str(saved_months.get(date(2026, 3, 1)))
    property_types = dict(connection.execute("""
        SELECT property_type_code, property_type_name FROM core.dim_property_type
    """).fetchall())
    metrics = connection.execute("""
        SELECT COUNT(*),
               COUNT(*) FILTER (WHERE postcode_match_status = 'MATCHED'),
               COUNT(*) FILTER (WHERE postcode_match_status = 'MISSING_POSTCODE'),
               COUNT(*) FILTER (WHERE postcode_match_status = 'UNMATCHED_POSTCODE'),
               COUNT(DISTINCT normalized_postcode) FILTER (WHERE postcode_match_status = 'UNMATCHED_POSTCODE'),
               COUNT(*) FILTER (WHERE inflation_source_file_id = %s),
               PERCENTILE_DISC(0.5) WITHIN GROUP (ORDER BY price_gbp),
               MIN(price_gbp), MAX(price_gbp), COUNT(*) FILTER (WHERE ppd_category = 'B'),
               COUNT(*) FILTER (WHERE ppd_category = 'B' AND price_gbp >= 100000000),
               COUNT(*) FILTER (WHERE geography_source_file_id <> %s)
        FROM core.fact_transactions WHERE source_file_id = %s
    """, (cpih_id, postcode_id, property_id)).fetchone()
    keys = ("transactions", "matched_postcodes", "missing_postcodes", "unmatched_postcodes",
            "distinct_unmatched_postcodes", "matched_inflation", "median_price", "min_price",
            "max_price", "category_b", "category_b_at_least_100m", "wrong_geography_release")
    result.update(zip(keys, metrics))
    transaction_count = result["transactions"]
    if (not transaction_count or transaction_count != result["staging"]["price_paid"]
            or transaction_count != result["matched_inflation"]
            or result["wrong_geography_release"] or not result["postcodes"]
            or result["postcodes"] != result["staging"]["postcode_directory"]
            or saved_months != monthly or property_types != PROPERTY_TYPES):
        raise ValueError(f"Staging and core reconciliation failed: {result}")
    result["postcode_match_pct"] = round(100 * result["matched_postcodes"] / transaction_count, 6)
    result["inflation_match_pct"] = round(100 * result["matched_inflation"] / transaction_count, 6)
    result["property_types"] = len(property_types)
    return result


def load(connection, raw_dir=RAW_DIR):
    """Return verified load metrics inside the caller's atomic transaction.

    The shared transaction lock serialises ingestion with setup and other loads.
    Staging, dimensions, facts and source registration commit together only if
    reconciliation succeeds. Only the small CPIH file is collected in memory.
    """
    manifest, postcode_path = verified_inputs(raw_dir)
    cpih_fields = ["label", "value"]
    cpih_rows = list(source_rows(raw_dir / CPIH.path, cpih_fields))
    monthly, metadata = monthly_cpih(cpih_rows)
    connection.execute("SELECT pg_advisory_xact_lock(313426899)")
    ids, replay = select_snapshots(connection, manifest, metadata["Release date"])
    property_id = ids["PRICE_PAID"]
    cpih_id = ids["CPIH_L522"]
    postcode_id = ids["ONSPD"]
    derived = Counter()
    sent = {}
    if replay:
        LOG.info("Exact snapshot set already exists. Reconciling without writing rows.")
    else:
        sent["cpih"] = stage(connection, "cpih", cpih_fields, cpih_id, cpih_rows)
        with ZipFile(raw_dir / POSTCODES.path) as archive:
            postcode_cleaner = PostcodeCleaner(geography_lookups(archive))

        def validate_postcode(row):
            """Check one row while counting valid but incomplete lookup details.

            These counters explain source limitations without changing raw rows
            or rejecting legitimate terminated and legacy-format postcodes.
            """
            _, _, _, country, region, authority, parts = postcode_cleaner.clean(row)
            derived[country] += 1
            if not parts[0]:
                derived["legacy_format"] += 1
            if not region:
                derived["no_region_name"] += 1
            if row[7] and not authority:
                derived["nonblank_unresolved_authority"] += 1

        validated_postcodes = source_rows(
            postcode_path, POSTCODE_FIELDS, header=True, validate=validate_postcode
        )
        sent["postcode_directory"] = stage(
            connection, "postcode_directory", POSTCODE_FIELDS, postcode_id, validated_postcodes
        )
        validated_properties = source_rows(
            raw_dir / PROPERTY_2025.path, PROPERTY_FIELDS, validate=property_values
        )
        sent["price_paid"] = stage(
            connection, "price_paid", PROPERTY_FIELDS, property_id, validated_properties
        )
        LOG.info("Promoting the postcode lookup")
        connection.execute((ROOT / "sql/dml/promote_geography.sql").read_text(encoding="utf-8"), (postcode_id,))
        copy_rows(connection, "core", "dim_inflation", ("source_file_id", "month_start", "index_value"),
                  ((cpih_id, period, value) for period, value in sorted(monthly.items())))
        with connection.cursor() as cursor:
            cursor.executemany("""
                INSERT INTO core.dim_property_type (property_type_code, property_type_name)
                VALUES (%s, %s) ON CONFLICT (property_type_code) DO NOTHING
            """, list(PROPERTY_TYPES.items()))
        LOG.info("Joining and promoting property transactions")
        connection.execute((ROOT / "sql/dml/promote_transactions.sql").read_text(encoding="utf-8"),
                           {"property_id": property_id, "postcode_id": postcode_id, "cpih_id": cpih_id})
    LOG.info("Reconciling staging and core before commit")
    result = reconcile(connection, ids, monthly)
    if sent and result["staging"] != sent:
        raise ValueError("Staging row counts differ from the rows sent by COPY")
    if result["staging"]["cpih"] != len(cpih_rows):
        raise ValueError("CPIH staging row count differs from source")
    return {
        "mode": "already_loaded" if replay else "loaded",
        "source_file_ids": ids, "cpih_release": metadata["Release date"],
        "postcode_cleaning": dict(derived), **result,
    }


def main():
    """Run initial ingestion and print metrics only after a successful commit.

    The connection context rolls back staging, core and registry writes together
    on an error. Database errors log SQLSTATE and constraint names rather than
    connection credentials.
    """
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    started = perf_counter()
    try:
        with connect() as connection:
            verify_target(connection)
            verify_catalog(connection)
            result = load(connection)
    except psycopg.Error as error:
        LOG.error("Load failed [SQLSTATE %s, constraint %s]. The transaction was rolled back.",
                  error.sqlstate or "unavailable", error.diag.constraint_name or "none")
        return 1
    except (OSError, ValueError, KeyError, csv.Error, InvalidOperation, BadZipFile, ConfigurationError) as error:
        LOG.error("Load failed: %s. The transaction was rolled back.", error)
        return 1
    result["elapsed_seconds"] = round(perf_counter() - started, 2)
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
