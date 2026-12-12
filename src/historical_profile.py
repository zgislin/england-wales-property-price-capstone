"""Profile complete reporting years while checking duplicates across all files.

CSV rows feed counters and price frequencies instead of a full in-memory table.
Transaction IDs and record hashes are written to disk partitions; sorting one
partition at a time limits duplicate-check memory. Workers keep complete years
together, then combine their partitions to detect duplicates across workers too.
"""

import csv
import hashlib
import logging
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from contextlib import ExitStack
from functools import partial
from itertools import combinations, groupby
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter, sleep
from uuid import UUID
from zipfile import ZipFile

from .clean import POSTCODE_FIELDS
from .config import CPIH, POSTCODES, RAW_DIR
from .historical import OUTPUT, read_manifest, selected_inputs, verified_file, write_json
from .profile import (
    POSTCODE_SHAPE, PROPERTY_CODES, PROPERTY_FIELDS, integer, postcode_key,
    postcode_rows, profile_cpih, transfer_date,
)

LOG = logging.getLogger(__name__)
BUCKETS = 64
# Every scratch record stores a 16-byte key followed by a 2-byte file index.
RECORD_SIZE = 18


def reference_keys(postcode_zip, cpih_csv):
    """Return postcode keys and valid CPIH months from verified reference paths.

    Keep only lookup keys needed for coverage checks. Reject duplicate postcode
    keys because a supposedly one-row lookup could multiply joined sale rows.
    """
    _, monthly = profile_cpih(cpih_csv)
    with ZipFile(postcode_zip) as archive, postcode_rows(archive) as stream:
        reader = csv.reader(stream, strict=True)
        if next(reader) != POSTCODE_FIELDS:
            raise ValueError("Unexpected national postcode CSV header")
        postcodes = set()
        for row in reader:
            key = postcode_key(row[2])
            if not key or key in postcodes:
                raise ValueError("The postcode lookup contains a blank or duplicate normalized key")
            postcodes.add(key)
    return postcodes, monthly


def median_price(frequencies):
    """Return the median from price frequencies, or None for no prices.

    Count toward the two middle ranks without expanding repeated prices. Odd
    totals use one middle value; even totals average the two middle values.
    """
    total = frequencies.total()
    if not total:
        return None
    ranks = ((total + 1) // 2, (total + 2) // 2)
    found, seen = [], 0
    for price, count in sorted(frequencies.items()):
        seen += count
        while len(found) < 2 and seen >= ranks[len(found)]:
            found.append(price)
        if len(found) == 2:
            return found[0] if found[0] == found[1] else sum(found) / 2


def scan_file(path, year, postcodes, monthly, prices, record_keys):
    """Return quality counters and date bounds for one reporting-year CSV.

    ``postcodes``/``monthly`` provide coverage keys. Update the supplied price
    Counter and call ``record_keys`` with each UUID (or None) and payload hash.
    Report invalid data rather than removing it from row and coverage totals.
    """
    counts, categories, statuses = Counter(), Counter(), Counter()
    first = last = None
    # Preserve unexpected source bytes so payload fingerprints remain faithful.
    with path.open(encoding="utf-8-sig", errors="surrogateescape", newline="") as stream:
        for row in csv.reader(stream, strict=True):
            counts["rows"] += 1
            if len(row) != len(PROPERTY_FIELDS):
                counts["invalid_width"] += 1
                counts["invalid_records"] += 1
                continue
            invalid = False
            try:
                identifier = UUID(row[0]).bytes
            except ValueError:
                identifier = None
                counts["invalid_id"] += 1
                invalid = True
            # NUL separates fields unambiguously because any source NUL is rejected.
            payload = "\0".join(row[1:]).encode("utf-8", errors="surrogateescape")
            if payload.count(b"\0") != len(row) - 2:
                raise ValueError(f"Embedded NUL at record {counts['rows']} in {path.name}")
            # Exclude the ID: identical sale details under different IDs matter too.
            record_keys(identifier, hashlib.blake2b(payload, digest_size=16).digest())
            try:
                day = transfer_date(row[2])
                first = day if first is None or day < first else first
                last = day if last is None or day > last else last
                if day.year != year:
                    counts["outside_year"] += 1
                    invalid = True
                counts["matched_inflation"] += row[2][:7] in monthly
            except ValueError:
                counts["invalid_date"] += 1
                invalid = True
            try:
                price = integer(row[1])
                prices[price] += 1
                if price <= 0 or price > 2**63 - 1:
                    counts["price_outside_domain"] += 1
                    invalid = True
            except ValueError:
                counts["invalid_price"] += 1
                invalid = True
            categories[row[14]] += 1
            statuses[row[15]] += 1
            if any(row[index] not in allowed for index, allowed in PROPERTY_CODES.items()):
                counts["unexpected_code"] += 1
                invalid = True
            key = postcode_key(row[3])
            if not key:
                counts["missing_postcode"] += 1
            else:
                if key in postcodes:
                    counts["matched_postcode"] += 1
                else:
                    counts["unmatched_postcode"] += 1
                if not POSTCODE_SHAPE.fullmatch(key):
                    counts["nonstandard_postcode"] += 1
            counts["invalid_records"] += invalid
    return counts, categories, statuses, first, last


def bucket_duplicates(paths, files):
    """Return within-file excess and cross-file key counts from scratch fragments.

    ``paths`` yields fragments for each partition, and ``files`` maps stored
    indices to names. Equal keys always share a partition, so sorting partitions
    separately still finds duplicates across files and across worker fragments.
    """
    within = Counter()
    across_pairs = Counter()
    cross_groups = 0
    for fragments in paths:
        records = []
        for path in fragments:
            with path.open("rb") as stream:
                records.extend(iter(partial(stream.read, RECORD_SIZE), b""))
        records.sort()
        for _, group in groupby(records, key=lambda record: record[:16]):
            first = next(group)
            second = next(group, None)
            if second is None:
                continue
            counts = Counter((int.from_bytes(first[16:]), int.from_bytes(second[16:])))
            counts.update(int.from_bytes(record[16:]) for record in group)
            for index, count in counts.items():
                within[files[index]] += count - 1
            if len(counts) > 1:
                cross_groups += 1
                for first_index, second_index in combinations(sorted(counts), 2):
                    across_pairs[f"{files[first_index]} | {files[second_index]}"] += 1
    return {
        "within_file_excess": dict(within),
        "cross_file_distinct_keys": cross_groups,
        "cross_file_pairs": dict(across_pairs),
    }


def profile_files(inputs, postcodes, monthly, scratch, *, verify=None, file_indices=None):
    """Return file/year profiles for ``(year, path)`` inputs using scratch storage.

    ``verify`` can check each snapshot immediately before scanning. With global
    ``file_indices``, leave duplicate fragments for the parent worker to merge;
    otherwise finish duplicate checks here. Price counts reset for each year.
    """
    inputs = sorted(inputs, key=lambda item: (item[0], item[1].name))
    files = [path.name for _, path in inputs]
    years, file_totals = {}, {}
    paths = {}
    for kind in ("ids", "payloads"):
        paths[kind] = [Path(scratch) / f"{kind}-{index}.bin" for index in range(BUCKETS)]
    with ExitStack() as stack:
        outputs = {}
        for kind, group in paths.items():
            outputs[kind] = [stack.enter_context(path.open("wb", buffering=256 * 1024)) for path in group]
        indexed = enumerate(inputs)
        for year, year_group in groupby(indexed, key=lambda item: item[1][0]):
            prices, counts, categories, statuses = Counter(), Counter(), Counter(), Counter()
            earliest = latest = None
            year_files = []
            for index, (_, path) in year_group:
                if verify is not None:
                    verify(path)
                file_index = (file_indices[path.name] if file_indices is not None else index).to_bytes(2)
                year_files.append(path.name)

                def record_keys(identifier, payload):
                    """Write the ID and payload hash with this file's global index.

                    Partition by the first byte so equal keys always meet during
                    duplicate checks without keeping all historical keys in RAM.
                    """
                    if identifier is not None:
                        outputs["ids"][identifier[0] % BUCKETS].write(identifier + file_index)
                    outputs["payloads"][payload[0] % BUCKETS].write(payload + file_index)

                metrics, codes, flags, first, last = scan_file(path, year, postcodes, monthly, prices, record_keys)
                counts.update(metrics)
                categories.update(codes)
                statuses.update(flags)
                file_totals[path.name] = {"year": year, "counts": dict(metrics)}
                if first is not None:
                    earliest = first if earliest is None else min(first, earliest)
                    latest = last if latest is None else max(last, latest)
                LOG.info("Profiled %s (%s rows)", path.name, f"{metrics['rows']:,}")
            total = counts["rows"]
            if not total:
                raise ValueError(f"No records in selected files for {year}")
            years[year] = {
                "files": year_files, "counts": dict(counts), "categories": dict(categories),
                "statuses": dict(statuses), "min_date": earliest.isoformat() if earliest else None,
                "max_date": latest.isoformat() if latest else None,
                "min_price": min(prices, default=None), "max_price": max(prices, default=None),
                "median_price": median_price(prices),
                "postcode_match_pct": round(100 * counts["matched_postcode"] / total, 6),
                "cpih_match_pct": round(100 * counts["matched_inflation"] / total, 6),
            }
    result = {"years": years, "files": file_totals}
    if file_indices is not None:
        return result
    return finish_duplicates(result, [Path(scratch)], files)


def finish_duplicates(result, scratches, files):
    """Return profiles plus duplicate summaries from all worker scratch directories.

    Merge fragments by partition before checking keys so parallel scans produce
    the same cross-file evidence as a single scan.
    """
    def fragments(kind):
        """Yield each partition's fragment paths across every worker directory."""
        for index in range(BUCKETS):
            yield [scratch / f"{kind}-{index}.bin" for scratch in scratches]

    LOG.info("Checking duplicate identifiers across files")
    identifiers = bucket_duplicates(fragments("ids"), files)
    LOG.info("Checking cross-file record payloads")
    payloads = bucket_duplicates(fragments("payloads"), files)
    for name, stats in result["files"].items():
        stats["duplicate_id_excess"] = identifiers["within_file_excess"].get(name, 0)
    return {**result, "identifiers": identifiers, "payloads": payloads}


def scan_shard(inputs, postcodes, monthly, scratch, file_indices):
    """Return one worker's year/file profiles, leaving key fragments in scratch.

    Use global file indices so the parent can attribute duplicates after merging
    fragments from workers that scanned different reporting years.
    """
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    return profile_files(inputs, postcodes, monthly, scratch, file_indices=file_indices)


def profile_parallel(inputs, postcodes, monthly, scratch, workers):
    """Return a combined profile after scanning whole years in separate processes.

    ``workers`` limits concurrency. Keeping each year's split files in one shard
    preserves year-level medians; final fragment merging finds cross-year keys.
    """
    groups = [list(group) for _, group in groupby(sorted(inputs), key=lambda item: item[0])]
    shards = []
    for worker_index in range(workers):
        shard = []
        for year_group in groups[worker_index::workers]:
            shard.extend(year_group)
        shards.append(shard)
    files = [path.name for _, path in sorted(inputs)]
    indices = {name: index for index, name in enumerate(files)}
    scratches = [Path(scratch) / str(index) for index in range(workers)]
    result = {"years": {}, "files": {}}
    with ProcessPoolExecutor(max_workers=workers) as pool:
        futures = []
        for shard, child in zip(shards, scratches):
            child.mkdir()
            futures.append(pool.submit(scan_shard, shard, postcodes, monthly, child, indices))
        for future in futures:
            run = future.result()
            for key in result:
                result[key].update(run[key])
    result["years"] = dict(sorted(result["years"].items()))
    return finish_duplicates(result, scratches, files)


def profile(plan, *, follow=False, workers=1):
    """Verify a saved selection plan and write the historical profile JSON report.

    ``follow`` waits for downloader manifest entries before scanning each file;
    otherwise inputs must already exist. ``workers`` selects serial or parallel
    scanning. Temporary duplicate partitions are removed after the report forms.
    """
    started = perf_counter()
    sources, manifest = selected_inputs(plan)
    by_name = {(RAW_DIR / source.path).name: source for source in sources}
    inputs = [(int(source.release), RAW_DIR / source.path) for source in sources]
    snapshots = {}

    def verify(path):
        """Verify a selected path and record its checksum in the report snapshots.

        When following downloads, wait for a published manifest entry rather
        than trusting file existence: a transfer may still be incomplete.
        """
        source = by_name[path.name]
        current = read_manifest(RAW_DIR)
        if follow and source.path not in current:
            LOG.info("Waiting for validated download %s", path.name)
            deadline = perf_counter() + 180
            while source.path not in current and perf_counter() < deadline:
                sleep(2)
                current = read_manifest(RAW_DIR)
        verified_file(source, current)
        snapshots[source.path] = current[source.path]["sha256"]

    postcodes, monthly = reference_keys(verified_file(POSTCODES, manifest), verified_file(CPIH, manifest))
    LOG.info("Loaded %s postcode keys and %s monthly CPIH keys", f"{len(postcodes):,}", len(monthly))
    OUTPUT.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="profile-", dir=OUTPUT) as scratch:
        if workers == 1:
            result = profile_files(inputs, postcodes, monthly, scratch, verify=verify)
        else:
            for _, path in inputs:
                verify(path)
            result = profile_parallel(inputs, postcodes, monthly, scratch, workers)
    result["snapshots"] = snapshots
    result["elapsed_seconds"] = round(perf_counter() - started, 2)
    result["total_rows"] = sum(year["counts"]["rows"] for year in result["years"].values())
    write_json(OUTPUT / "profile.json", result)
    LOG.info("Profile completed: %s rows in %.2f seconds", f"{result['total_rows']:,}", result["elapsed_seconds"])
