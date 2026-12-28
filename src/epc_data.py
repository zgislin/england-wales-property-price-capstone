"""Import authorised EPC downloads and match recorded addresses conservatively.

The government bulk download needs a GOV.UK One Login. This module starts with
a CSV the operator has already obtained. SQLite keeps a large certificate file
on disk; the dashboard reads only one address and never downloads data itself.
An exact address match and a certificate dated on or before the sale avoid
silently attaching a neighbour's details or a later renovation to an old sale.
"""

import argparse
import csv
import hashlib
import json
import re
import sqlite3
from contextlib import closing
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

from .analysis import REPORT_DIR
from .dashboard_data import DashboardDataError, live_signature, load_release
from .property_sales import full_postcode

CACHE = REPORT_DIR / "epc_context.sqlite"
SCHEMA_VERSION = 1
SOURCE = "https://get-energy-performance-data.communities.gov.uk/"


def address_key(value):
    """Ignore punctuation and spacing while preserving every address word/number."""
    return " ".join(re.sub(r"[^\w\s]", " ", value.upper()).replace("_", " ").split())


def parse_date(value):
    """Accept ISO exports and common day/month/year CSV dates explicitly."""
    text = str(value or "").strip()
    for pattern in ("%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(text[:10], pattern).date()
        except ValueError:
            continue
    return None


def certificate(row):
    """Return usable certificate fields, leaving malformed records out of matches."""
    fields = {}
    for name, value in row.items():
        if name is not None:
            key = re.sub(r"[\s-]+", "_", name.strip().upper())
            fields[key] = (value or "").strip()
    postcode = full_postcode(fields.get("POSTCODE", ""))
    parts = [fields.get(f"ADDRESS{number}", "") for number in (1, 2, 3)]
    address = address_key(" ".join(parts).strip() or fields.get("ADDRESS", ""))
    inspected = parse_date(fields.get("INSPECTION_DATE"))
    try:
        area = Decimal(fields.get("TOTAL_FLOOR_AREA", ""))
    except InvalidOperation:
        return None
    if not postcode or not address or inspected is None or not area.is_finite() or area <= 0:
        return None
    rating = fields.get("CURRENT_ENERGY_RATING", "").upper()
    if rating not in "ABCDEFG" or len(rating) != 1:
        rating = None
    identifier = fields.get("LMK_KEY") or fields.get("RRN")
    if not identifier:
        # An export without certificate IDs still needs deterministic deduplication.
        identifier = hashlib.sha256(json.dumps(fields, sort_keys=True).encode()).hexdigest()
    return (postcode, address, inspected.isoformat(), identifier, str(area.normalize()), rating)


def fingerprint(path):
    """Hash source bytes in small blocks so provenance does not require RAM-sized files."""
    checksum = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            checksum.update(block)
    return checksum.hexdigest()


def import_certificates(path, signature, target=CACHE):
    """Atomically replace the local index after a complete, validated CSV import.

    The old index stays usable if a new file is malformed or interrupted. Source
    counts distinguish unusable rows from duplicate certificates, so a small
    match rate cannot be mistaken for complete coverage.
    """
    path, target = Path(path), Path(target)
    checksum = fingerprint(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(".sqlite.part")
    temporary.unlink(missing_ok=True)
    seen = usable = 0
    try:
        with closing(sqlite3.connect(temporary)) as connection, connection:
            connection.execute("""
                CREATE TABLE certificates (
                    postcode TEXT NOT NULL, address_key TEXT NOT NULL,
                    inspected_on TEXT NOT NULL, certificate_id TEXT NOT NULL,
                    floor_area_m2 TEXT NOT NULL, energy_rating TEXT,
                    PRIMARY KEY (postcode, address_key, inspected_on, certificate_id)
                )
            """)
            connection.execute("CREATE TABLE metadata (payload TEXT NOT NULL)")
            # Exact duplicate rows are harmless. Conflicting copies of the same
            # certificate must fail the import rather than silently keep the first.
            connection.execute("""
                CREATE TRIGGER conflicting_certificate BEFORE INSERT ON certificates
                WHEN EXISTS (
                    SELECT 1 FROM certificates AS c
                    WHERE c.postcode = NEW.postcode AND c.address_key = NEW.address_key
                      AND c.inspected_on = NEW.inspected_on AND c.certificate_id = NEW.certificate_id
                      AND (c.floor_area_m2 <> NEW.floor_area_m2 OR c.energy_rating IS NOT NEW.energy_rating)
                )
                BEGIN SELECT RAISE(ABORT, 'Conflicting measurements repeat a certificate ID'); END
            """)
            with path.open(newline="", encoding="utf-8-sig") as stream:
                reader = csv.DictReader(stream)
                if not reader.fieldnames or not any("FLOOR" in name.upper() for name in reader.fieldnames):
                    raise ValueError("The CSV needs domestic EPC address, date and total-floor-area columns.")
                batch = []
                for row in reader:
                    seen += 1
                    parsed = certificate(row)
                    if parsed is not None:
                        usable += 1
                        batch.append(parsed)
                    if len(batch) >= 10000:
                        connection.executemany("INSERT OR IGNORE INTO certificates VALUES (?, ?, ?, ?, ?, ?)", batch)
                        batch.clear()
                connection.executemany("INSERT OR IGNORE INTO certificates VALUES (?, ?, ?, ?, ?, ?)", batch)
            count, = connection.execute("SELECT count(*) FROM certificates").fetchone()
            if not count:
                raise ValueError("No usable domestic EPC certificates were found; the previous index was preserved.")
            metadata = {
                "schema_version": SCHEMA_VERSION, "signature": signature,
                "source_url": SOURCE, "source_filename": path.name,
                "source_sha256": checksum, "imported_at": datetime.now(UTC).isoformat(timespec="seconds"),
                "source_rows": seen, "usable_rows": usable, "indexed_certificates": count,
                "unusable_rows": seen - usable, "duplicate_rows": usable - count,
            }
            connection.execute("INSERT INTO metadata VALUES (?)", (json.dumps(metadata),))
        temporary.replace(target)
    except Exception:
        temporary.unlink(missing_ok=True)
        raise
    return metadata


def match_certificate(signature, postcode, address, as_of, cache=CACHE):
    """Find an exact recorded-address certificate known by the requested sale date.

    Conflicting measurements on the latest inspection date are ambiguous and
    return no match. Missing data never becomes an invented size or rating.
    """
    cache = Path(cache)
    if not cache.exists():
        return None
    key = full_postcode(postcode)
    house, unit, street = address
    normal_address = address_key(" ".join((unit, house, street)))
    if isinstance(as_of, datetime):
        as_of = as_of.date()
    if not key or not normal_address or not isinstance(as_of, date):
        raise ValueError("An EPC match needs a full postcode, recorded address and sale date.")
    try:
        with closing(sqlite3.connect(cache.resolve().as_uri() + "?mode=ro", uri=True)) as connection:
            metadata = json.loads(connection.execute("SELECT payload FROM metadata").fetchone()[0])
            if metadata["signature"] != signature or metadata["schema_version"] != SCHEMA_VERSION:
                raise DashboardDataError("The EPC index belongs to a different release and needs reimporting.")
            rows = connection.execute("""
                SELECT inspected_on, certificate_id, floor_area_m2, energy_rating
                FROM certificates
                WHERE postcode = ? AND address_key = ? AND inspected_on <= ?
                ORDER BY inspected_on DESC, certificate_id
            """, (key, normal_address, as_of.isoformat())).fetchall()
            if not rows:
                return None
            latest_date = rows[0][0]
            latest = [row for row in rows if row[0] == latest_date]
            if len({(row[2], row[3]) for row in latest}) != 1:
                return None
            inspected, identifier, area, rating = latest[0]
            return {
                "inspected_on": inspected, "certificate_id": identifier,
                "floor_area_m2": Decimal(area), "energy_rating": rating,
                "source_url": metadata["source_url"], "source_sha256": metadata["source_sha256"],
                "match_method": "Exact normalised postcode and recorded address",
            }
    except (sqlite3.Error, OSError, ValueError, KeyError, TypeError) as error:
        raise DashboardDataError("The local EPC index is unreadable; check or reimport the authorised CSV.") from error


def main(argv=None):
    """Import only a named local file; never request credentials or start a download."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--import-csv", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        signature = live_signature(load_release()[0])
        result = import_certificates(args.import_csv, signature)
    except (DashboardDataError, OSError, ValueError, sqlite3.Error) as error:
        raise SystemExit(f"Could not import the EPC data: {error}") from error
    print(f"Indexed {result['indexed_certificates']:,} certificates; skipped {result['unusable_rows']:,} unusable rows.")


if __name__ == "__main__":
    main()
