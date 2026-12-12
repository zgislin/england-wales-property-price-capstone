"""Measure saved source quality and likely join behavior before loading a database.

Profiles report missing values, invalid formats, duplicate keys and lookup
coverage without changing source files. Rows are read in batches; most summaries
keep counts rather than whole records. Exact key checks intentionally retain key
sets so duplicate and join counts stay exact.
"""

import argparse
import csv
import io
import json
import logging
import math
import re
from collections import Counter
from datetime import date
from decimal import Decimal, InvalidOperation
from itertools import chain, islice
from pathlib import Path
from uuid import UUID
from zipfile import BadZipFile, ZipFile

from .config import CPIH, POSTCODES, PROPERTY_2025, RAW_DIR
from .ingest import fingerprint

LOG = logging.getLogger(__name__)
BATCH_SIZE = 20_000
DISTINCT_LIMIT = 1_000
PROPERTY_FIELDS = (
    "transaction_id price transfer_date postcode property_type old_new duration "
    "paon saon street locality town_city district county ppd_category record_status"
).split()
PROPERTY_CODES = {
    4: set("DSTFO"), 5: set("YN"), 6: set("FLU"), 14: set("AB"), 15: set("ACD"),
}
POSTCODE_MEMBER = "Data/ONSPD_MAY_2026_UK.csv"
ENGLAND_WALES = {"E92000001", "W92000004"}
POSTCODE_SHAPE = re.compile(r"(?:GIR0AA|[A-Z]{1,2}[0-9][A-Z0-9]?[0-9][A-Z]{2})")
MONTHS = {name: index for index, name in enumerate(
    "JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split(), 1
)}


def postcode_key(value):
    """Return a comparison key by uppercasing text and removing all whitespace.

    Official postcode columns use different padding, so raw text is unsuitable
    as a join key. Shape validation is separate to keep legacy keys visible.
    """
    return "".join(value.upper().split())


def batches(rows, width, label):
    """Yield width-checked lists from a CSV iterator, capped at BATCH_SIZE rows.

    ``label`` identifies malformed records in errors. Checking width before
    positional access prevents missing or extra fields from shifting meaning.
    """
    count = 0
    while batch := list(islice(rows, BATCH_SIZE)):
        for row in batch:
            count += 1
            if len(row) != width:
                raise ValueError(f"{label} record {count} has {len(row)} columns, expected {width}")
        if count % (BATCH_SIZE * 25) == 0:
            LOG.info("Scanned %s %s records", f"{count:,}", label)
        yield batch


class Columns:
    """Accumulate column quality statistics while retaining bounded value sets."""

    def __init__(self, names, parsers=None):
        """Set source column names and optional text-to-value validation functions.

        Distinct values are retained only up to DISTINCT_LIMIT; exact large
        cardinalities are unnecessary for this per-column overview.
        """
        self.names = names
        self.parsers = parsers or {}
        self.rows = 0
        self.missing = Counter()
        self.invalid = Counter()
        self.values = {name: set() for name in names}
        self.ranges = {}

    def add(self, batch):
        """Add a width-checked batch to blank, distinct, invalid and range counts.

        Count repeated text first so typed parsing runs once per distinct value
        in the batch while invalid counts still represent source rows.
        """
        self.rows += len(batch)
        for name, values in zip(self.names, zip(*batch)):
            counts = Counter(values)
            for value in [value for value in counts if not value.strip()]:
                self.missing[name] += counts.pop(value)
            seen = self.values[name]
            if seen is not None:
                seen.update(counts)
                if len(seen) > DISTINCT_LIMIT:
                    # Stop retaining high-cardinality values to keep memory bounded.
                    self.values[name] = None
            if name in self.parsers:
                for value, count in counts.items():
                    try:
                        parsed = self.parsers[name](value)
                    except (ValueError, InvalidOperation):
                        self.invalid[name] += count
                        continue
                    low, high = self.ranges.get(name, (parsed, parsed))
                    self.ranges[name] = min(low, parsed), max(high, parsed)

    def result(self):
        """Return JSON-ready measurements, preserving the source column order."""
        fields = {}
        for name in self.names:
            distinct_values = self.values[name]
            fields[name] = {
                "missing": self.missing[name],
                "missing_pct": round(100 * self.missing[name] / self.rows, 5) if self.rows else 0,
                "distinct_nonblank": len(distinct_values) if distinct_values is not None else ">1000",
            }
            if name in self.parsers:
                fields[name]["invalid_nonblank"] = self.invalid[name]
                fields[name]["range"] = (
                    [str(value) for value in self.ranges[name]] if name in self.ranges else None
                )
        return {
            "rows": self.rows,
            "columns": len(self.names),
            "fields": fields,
        }


class Keys:
    """Track exact unique keys and the excess occurrences of repeated keys."""

    def __init__(self):
        """Create the seen-key set and a separate counter for duplicate excess."""
        self.seen = set()
        self.repeated = Counter()

    def add(self, key):
        """Record one key, counting only occurrences after its first as excess."""
        if key in self.seen:
            self.repeated[key] += 1
        else:
            self.seen.add(key)


def exact_duplicates(rows, key, repeated):
    """Return excess identical rows among keys already known to be repeated.

    ``rows`` is a fresh CSV iterator, ``key`` extracts its business key, and
    ``repeated`` contains duplicate keys from the first pass. Restricting the
    second pass keeps unique full rows out of memory and distinguishes a reused
    identifier from an exact repeated record.
    """
    seen = set()
    excess = 0
    for row in rows:
        if key(row) in repeated:
            record = tuple(row)
            excess += record in seen
            seen.add(record)
    return excess


def integer(value):
    """Return an int from signed ASCII digits; reject separators and other text.

    A strict source contract avoids accepting decimal prices or Unicode digits
    that the database's whole-pound source field does not represent.
    """
    if not re.fullmatch(r"[+-]?[0-9]+", value):
        raise ValueError(value)
    return int(value)


def decimal(value):
    """Return a finite Decimal from source text, preserving its exact precision.

    Binary floating point would introduce rounding before inflation arithmetic;
    NaN and infinite values cannot serve as valid CPIH observations.
    """
    number = Decimal(value)
    if not number.is_finite():
        raise ValueError(value)
    return number


def transfer_date(value):
    """Return a date from the published ``YYYY-MM-DD 00:00`` source format.

    Validate the entire text so an unexpected time is not silently discarded.
    """
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2} 00:00", value):
        raise ValueError(value)
    return date.fromisoformat(value[:10])


def year_month(value):
    """Return the first day of a valid compact ``YYYYMM`` postcode lifecycle month."""
    if not re.fullmatch(r"[0-9]{6}", value):
        raise ValueError(value)
    return date(int(value[:4]), int(value[4:]), 1)


def month_span(first, last):
    """Yield ``YYYY-MM`` keys from first through last, including both months.

    Calendar month offsets avoid assuming that every month has the same length.
    """
    for offset in range(first.year * 12 + first.month - 1, last.year * 12 + last.month):
        year, month = divmod(offset, 12)
        yield f"{year:04}-{month + 1:02}"


def profile_cpih(path):
    """Return a CPIH quality report and valid monthly values keyed by YYYY-MM.

    The CSV at ``path`` mixes metadata, annual, quarterly and monthly rows.
    Keep monthly values as lists so duplicate months remain visible instead of
    silently overwriting the observation that a transaction would join to.
    """
    columns = Columns(["label", "value"])
    data = Columns(["period", "index"], {"index": decimal})
    metadata, monthly, by_frequency = {}, {}, {}
    labels, frequencies, issues = Counter(), Counter(), Counter()
    seen_rows = set()
    exact = 0
    with path.open(encoding="utf-8-sig", newline="") as stream:
        for batch in batches(csv.reader(stream, strict=True), 2, "CPIH"):
            columns.add(batch)
            for label, value in batch:
                record = (label, value)
                exact += record in seen_rows
                seen_rows.add(record)
                if re.fullmatch(r"[0-9]{4}", label):
                    frequency = "annual"
                elif re.fullmatch(r"[0-9]{4} Q[1-4]", label):
                    frequency = "quarterly"
                elif label[:4].isdigit() and label[4:5] == " " and label[5:] in MONTHS:
                    frequency = "monthly"
                elif label in {
                    "Title", "CDID", "Source dataset ID", "PreUnit", "Unit",
                    "Release date", "Next release", "Important notes",
                }:
                    metadata[label] = value
                    frequencies["metadata"] += 1
                    continue
                else:
                    issues["unexpected_label"] += 1
                    continue
                frequencies[frequency] += 1
                labels[label] += 1
                data.add([[label, value]])
                try:
                    number = decimal(value)
                    if number <= 0:
                        raise ValueError(value)
                except (ValueError, InvalidOperation):
                    issues["invalid_or_missing_index"] += 1
                    continue
                by_frequency.setdefault(frequency, []).append(number)
                if frequency == "monthly":
                    monthly.setdefault(f"{label[:4]}-{MONTHS[label[5:]]:02}", []).append(number)
    if metadata.get("CDID") != "L522" or not monthly:
        raise ValueError("Expected ONS L522 metadata and monthly observations")
    first, last = min(monthly), max(monthly)
    missing = [
        month for month in month_span(date.fromisoformat(first + "-01"), date.fromisoformat(last + "-01"))
        if month not in monthly
    ]
    return {
        **columns.result(), "observations": data.result(), "metadata": metadata,
        "frequencies": frequencies, "issues": issues, "exact_duplicate_excess": exact,
        "duplicate_period_excess": sum(count - 1 for count in labels.values()),
        "duplicate_month_excess": sum(count - 1 for label, count in labels.items() if label[5:] in MONTHS),
        "monthly_range": [first, last], "missing_months_within_range": missing,
        "missing_months_from_1995": [
            month for month in month_span(date(1995, 1, 1), date.fromisoformat(last + "-01"))
            if month not in monthly
        ],
        "months_from_1995": sum(month >= "1995-01" for month in monthly),
        "index_ranges": {kind: [str(min(values)), str(max(values))] for kind, values in by_frequency.items()},
        "march_2026": [str(value) for value in monthly.get("2026-03", [])],
        "january_2025": [str(value) for value in monthly.get("2025-01", [])],
    }, monthly


def price_summary(prices):
    """Return nearest-rank percentiles and a two-decimal mean from price counts.

    ``prices`` maps integer prices to row frequencies. Cumulative counts preserve
    every sale's weight without expanding one list entry per transaction.
    """
    total = prices.total()
    if not total:
        return {}
    targets = {p: math.ceil(total * p / 100) for p in (1, 5, 25, 50, 75, 95, 99)}
    result = {"mean": round(sum(value * count for value, count in prices.items()) / total, 2)}
    seen = 0
    for value, count in sorted(prices.items()):
        seen += count
        while targets:
            percentile = next(iter(targets))
            if seen < targets[percentile]:
                break
            result[f"p{percentile}"] = value
            del targets[percentile]
    return result


def profile_property(path, monthly, expected_year):
    """Return a property report, postcode row counts and missing-CPIH counts.

    Read the headerless file at ``path`` against ``expected_year`` and the valid
    month keys in ``monthly``. Report questionable data rather than filtering it
    out, so the profile explains what cleaning and joins will need to handle.
    """
    columns = Columns(PROPERTY_FIELDS, {"price": integer, "transfer_date": transfer_date})
    keys, prices, issues, months = Keys(), Counter(), Counter(), Counter()
    postcodes, raw_postcodes, missing_cpi_by_key = Counter(), set(), Counter()
    codes = {PROPERTY_FIELDS[index]: Counter() for index in PROPERTY_CODES}

    def id_key(row):
        """Return canonical UUID bytes or the original invalid identifier text.

        UUID spelling differences must not hide duplicate transaction IDs.
        """
        try:
            return UUID(row[0]).bytes
        except ValueError:
            return row[0]

    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = csv.reader(stream, strict=True)
        first = next(rows)
        if first and first[0].strip().lower() in {"transaction unique identifier", "transaction_id"}:
            raise ValueError("Unexpected header in a headerless Price Paid file")
        for batch in batches(chain([first], rows), len(PROPERTY_FIELDS), "property"):
            columns.add(batch)
            for row in batch:
                identifier = id_key(row)
                keys.add(identifier)
                issues["invalid_nonblank_id"] += bool(row[0].strip()) and isinstance(identifier, str)
                for index, allowed in PROPERTY_CODES.items():
                    codes[PROPERTY_FIELDS[index]][row[index]] += 1
                    issues[f"unexpected_{PROPERTY_FIELDS[index]}"] += row[index] not in allowed
                try:
                    prices[integer(row[1])] += 1
                except ValueError:
                    pass  # The column summary counts invalid nonblank values.
                try:
                    sale = transfer_date(row[2])
                    issues["outside_expected_year"] += sale.year != expected_year
                    month = sale.isoformat()[:7]
                except ValueError:
                    month = None
                if month:
                    months[month] += 1
                postcode = postcode_key(row[3])
                raw_postcodes.add(row[3])
                postcodes[postcode] += 1
                if month not in monthly:
                    missing_cpi_by_key[postcode] += 1
                if postcode:
                    issues["postcode_unexpected_shape"] += not bool(POSTCODE_SHAPE.fullmatch(postcode))
                    issues["postcode_noncanonical_format"] += row[3] != f"{postcode[:-3]} {postcode[-3:]}"
    exact = 0
    if keys.repeated:
        # Re-read only when needed; full rows are stored only for duplicate IDs.
        with path.open(encoding="utf-8-sig", newline="") as stream:
            exact = exact_duplicates(csv.reader(stream, strict=True), id_key, keys.repeated)
    return {
        **columns.result(), "has_header": False, "codes": codes, "issues": issues,
        "exact_duplicate_excess": exact,
        "nonblank_id_distinct": len(keys.seen) - int("" in keys.seen),
        "duplicate_id_keys": sum(bool(key) for key in keys.repeated),
        "duplicate_id_excess": sum(count for key, count in keys.repeated.items() if key),
        "raw_postcode_distinct": sum(bool(value.strip()) for value in raw_postcodes),
        "normalized_postcode_distinct": sum(bool(key) for key in postcodes),
        "price_distinct": len(prices), "price_summary": price_summary(prices),
        "zero_prices": prices[0], "negative_prices": sum(n for p, n in prices.items() if p < 0),
        "prices_at_least_1m": sum(n for p, n in prices.items() if p >= 1_000_000),
        "prices_at_least_10m": sum(n for p, n in prices.items() if p >= 10_000_000),
        "prices_at_least_100m": sum(n for p, n in prices.items() if p >= 100_000_000),
        "months": months,
    }, postcodes, missing_cpi_by_key


def postcode_rows(archive):
    """Return a newline-aware UTF-8/BOM text stream for the national ZIP member.

    The caller closes the returned stream. Opening inside the ZIP avoids an
    extra extracted copy of the large national CSV during profiling.
    """
    return io.TextIOWrapper(archive.open(POSTCODE_MEMBER), encoding="utf-8-sig", newline="")


def profile_postcodes(archive, property_keys):
    """Return a postcode report and UK, England/Wales, current and ended counts.

    ``archive`` is the official ZIP; ``property_keys`` contains normalized sale
    postcode keys. Retain lookup multiplicities only for those keys so join
    inflation can be measured without materializing the joined source rows.
    """
    parsers = dict.fromkeys(("east1m", "north1m", "gridind", "usrtypind", "imd20ind"), integer)
    parsers.update(dict.fromkeys(("lat", "long"), decimal))
    parsers.update(dict.fromkeys(("dointr", "doterm"), year_month))
    keys, issues, matched, england_wales, current, terminated = (
        Keys(), Counter(), Counter(), Counter(), Counter(), Counter()
    )
    countries, regions, country_regions, grid_quality = Counter(), Counter(), Counter(), Counter()
    alternate_formats = {"pcd7": set(), "pcd8": set(), "pcds": set()}
    with postcode_rows(archive) as stream:
        rows = csv.reader(stream, strict=True)
        header = next(rows)
        if len(set(header)) != len(header):
            raise ValueError("Duplicate ONSPD header names")
        columns = Columns(header, parsers)
        indexes = [header.index(name) for name in (
            "pcd7", "pcd8", "pcds", "dointr", "doterm", "ctry25cd", "rgn25cd", "gridind", "lat", "long"
        )]
        for batch in batches(rows, len(header), "postcodes"):
            columns.add(batch)
            for row in batch:
                pcd7, pcd8, pcds, introduced, ended, country, region, grid, lat, lon = (
                    row[index] for index in indexes
                )
                key = postcode_key(pcds)
                keys.add(key)
                countries[country] += 1
                regions[region] += 1
                country_regions[(country, region)] += 1
                grid_quality[grid] += 1
                issues["terminated" if ended.strip() else "current"] += 1
                issues["termination_before_introduction"] += bool(ended and introduced and ended < introduced)
                issues["postcode_unexpected_shape"] += bool(key and not POSTCODE_SHAPE.fullmatch(key))
                issues["coordinate_99_999999"] += lat == "99.999999" or lon == "99.999999"
                outward, inward = key[:-3], key[-3:]
                for name, actual, expected in (
                    ("pcd7", pcd7, outward.ljust(4) + inward),
                    ("pcd8", pcd8, outward.ljust(5) + inward),
                    ("pcds", pcds, f"{outward} {inward}"),
                ):
                    if actual != expected:
                        issues[f"{name}_format_mismatch"] += 1
                        alternate_formats[name].add(key)
                if key and key in property_keys:
                    matched[key] += 1
                    if country in ENGLAND_WALES:
                        england_wales[key] += 1
                    if ended.strip():
                        terminated[key] += 1
                    else:
                        current[key] += 1
    exact = 0
    if keys.repeated:
        with postcode_rows(archive) as stream:
            rows = csv.reader(stream, strict=True)
            next(rows)
            exact = exact_duplicates(rows, lambda row: postcode_key(row[indexes[2]]), keys.repeated)
    lookup_files = [
        name for name in archive.namelist()
        if name.startswith("Documents/") and name.lower().endswith(".csv")
    ]
    return {
        **columns.result(), "issues": issues, "country_codes": countries,
        "region_codes": regions, "grid_quality_codes": grid_quality,
        "region_codes_by_country": {
            country: {region: count for (code, region), count in country_regions.items() if code == country}
            for country in countries
        },
        "normalized_key_distinct": len(keys.seen) - int("" in keys.seen),
        "duplicate_key_excess": sum(count for key, count in keys.repeated.items() if key),
        "duplicate_keys": sum(bool(key) for key in keys.repeated),
        "exact_duplicate_excess": exact, "format_exception_keys": {
            name: len(values) for name, values in alternate_formats.items()
        },
        "lookup_csv_count": len(lookup_files),
        "lookup_examples": [
            name for name in lookup_files if Path(name).name.startswith(("CTRY ", "RGN ", "LAD ", "SSR "))
        ],
    }, matched, england_wales, current, terminated


def join_counts(left, right):
    """Return join coverage and output sizes from key-to-row-count mappings.

    Matching keys contribute left_count * right_count rows to an inner join.
    Blank keys are treated as missing, preventing blank-to-blank false matches.
    This exposes duplicate lookup rows that could multiply sales after a join.
    """
    matched = inner = multi_rows = multi_keys = many_many_keys = 0
    for key, count in left.items():
        multiplicity = right.get(key, 0) if key else 0
        if multiplicity:
            matched += count
            inner += count * multiplicity
        if multiplicity > 1:
            multi_keys += 1
            multi_rows += count
            many_many_keys += count > 1
    total = sum(left.values())
    return {
        "matched_rows": matched, "unmatched_rows": total - matched,
        "match_pct": round(100 * matched / total, 6) if total else 0,
        "unmatched_nonblank_keys": sum(bool(key) and not right.get(key) for key in left),
        "blank_or_invalid_left_rows": sum(count for key, count in left.items() if not key),
        "inner_join_rows": inner, "left_join_rows": inner + total - matched,
        "multi_match_keys": multi_keys, "multi_match_left_rows": multi_rows,
        "many_to_many_keys": many_many_keys,
    }


def run(raw_dir):
    """Verify raw_dir snapshots against their manifest and return all profiles.

    Size and checksum checks tie each result to the acquired source bytes.
    Relationship counts estimate join coverage and multiplication before loading.
    """
    manifest = json.loads((raw_dir / "manifest.json").read_text(encoding="utf-8"))
    snapshots = {}
    for source in (PROPERTY_2025, CPIH, POSTCODES):
        entry = manifest[source.path]
        path = raw_dir / source.path
        if path.stat().st_size != entry["size_bytes"] or fingerprint(path) != entry["sha256"]:
            raise ValueError(f"Source differs from the acquisition manifest: {source.path}")
        snapshots[source.path] = {key: entry[key] for key in ("downloaded_at", "size_bytes", "sha256")}
    cpih, months = profile_cpih(raw_dir / CPIH.path)
    prop, property_keys, missing_cpi = profile_property(raw_dir / PROPERTY_2025.path, months, 2025)
    with ZipFile(raw_dir / POSTCODES.path) as archive:
        post, matched, ew, current, terminated = profile_postcodes(archive, property_keys)
    monthly_counts = prop["months"].copy()
    # Keep invalid dates in the denominator so match percentages cover all rows.
    monthly_counts[""] = prop["rows"] - monthly_counts.total()
    relationships = {
        "postcode_uk": join_counts(property_keys, matched),
        "postcode_england_wales": join_counts(property_keys, ew),
        "postcode_current": join_counts(property_keys, current),
        "postcode_terminated": join_counts(property_keys, terminated),
        "cpih_monthly": join_counts(monthly_counts, {month: len(values) for month, values in months.items()}),
        "both_uk_matched_rows": sum(
            property_keys[key] - missing_cpi[key] for key in matched
        ),
    }
    return {"snapshots": snapshots, "property": prop, "cpih": cpih, "postcodes": post,
            "relationships": relationships}


def main(argv=None):
    """Print aggregate JSON for CLI arguments and return 0 or a failure status.

    ``argv`` permits explicit test arguments; None reads the process command line.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw-dir", type=Path, default=RAW_DIR)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    try:
        print(json.dumps(run(args.raw_dir), indent=2))
    except (OSError, ValueError, KeyError, StopIteration, csv.Error, BadZipFile) as error:
        LOG.error("Profiling failed: %s", error)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
