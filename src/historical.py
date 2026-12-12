"""Plan, acquire and profile a pinned set of complete property reporting years.

The assess operation records a complete 1995–2025 source selection, publisher
sizes and storage checks. Later operations reuse that plan and verify checksums
so historical results remain tied to the original 2025 snapshot and selected
files. Assess reads database/storage metadata; download alone transfers data.
"""

import argparse
import csv
import json
import logging
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from pathlib import Path
from shutil import disk_usage
from time import perf_counter
from urllib.parse import urlsplit
from zipfile import BadZipFile

import requests

from .config import PROPERTY_2025, PROPERTY_HOSTS, RAW_DIR, Source
from .ingest import AcquisitionError, TIMEOUT, acquire, fingerprint, property_sources, retry

LOG = logging.getLogger(__name__)
OUTPUT = RAW_DIR.parent / "historical"
PLAN = OUTPUT / "selection.json"
START_YEAR, END_YEAR = 1995, 2025
# Duplicate-key profiling needs scratch files as well as the downloaded CSVs.
SCRATCH_AND_RESERVE_BYTES = 8 * 1024**3


def write_json(path, result):
    """Write a result dictionary at path using an atomic JSON replacement.

    A temporary sibling prevents interrupted writes from leaving a partial plan
    or report that the next operation could mistake for completed evidence.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".json.part")
    temporary.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def read_manifest(raw_dir):
    """Return the downloader's provenance dictionary from raw_dir/manifest.json.

    Reading the current file lets a following profiler see each newly completed
    download, which is recorded by an atomic manifest replacement.
    """
    return json.loads((raw_dir / "manifest.json").read_text(encoding="utf-8"))


def validate_selection(sources):
    """Validate a Source sequence covering exactly 1995–2025; return nothing.

    Each year must have one whole file or both split parts from a known host.
    Mixing those forms would double-count sales; missing parts would omit sales.
    The 2025 source must also retain the established snapshot URL.
    """
    by_year = {}
    for source in sources:
        if not re.fullmatch(r"\d{4}", source.release):
            raise ValueError("Historical file has an invalid reporting year")
        year = int(source.release)
        url = urlsplit(source.url)
        if (source.dataset != "price_paid" or url.scheme not in {"http", "https"}
                or url.hostname not in PROPERTY_HOSTS
                or source.path != f"price_paid/{url.path.rsplit('/', 1)[-1]}"):
            raise ValueError(f"Unrecognized historical source: {source.path}")
        by_year.setdefault(year, []).append(source.path)
    if set(by_year) != set(range(START_YEAR, END_YEAR + 1)):
        raise ValueError("Selection must cover 1995 through 2025")
    for year, paths in by_year.items():
        whole = [f"price_paid/pp-{year}.csv"]
        split = [f"price_paid/pp-{year}-part{part}.csv" for part in (1, 2)]
        if sorted(paths) not in (whole, split):
            raise ValueError(f"Overlapping or incomplete selection for {year}")
    if PROPERTY_2025 not in sources:
        raise ValueError("Selection must keep the existing 2025 snapshot URL")


def publisher_size(source):
    """Return a Source's positive publisher byte size using a retried HEAD request.

    Planning storage from headers avoids downloading large files merely to learn
    their size. Identity encoding makes Content-Length describe the saved bytes.
    """
    def head():
        """Read Content-Length and fail if it cannot support a storage estimate."""
        with requests.head(source.url, timeout=TIMEOUT, allow_redirects=True,
                           headers={"Accept-Encoding": "identity"}) as response:
            response.raise_for_status()
            length = response.headers.get("Content-Length", "")
            if not length.isdecimal() or int(length) <= 0:
                raise AcquisitionError(f"No positive publisher Content-Length for {source.path}")
            return int(length)
    return retry(head, source.path)


def assess():
    """Save and print the source/storage plan, raising if workspace space is short.

    Read official listings, the existing manifest and database size metadata.
    The plan pins 2025's checksum and budgets pending downloads plus scratch
    space, allowing later download/profile operations to reuse this decision.
    """
    from .database import connect, verify_target

    with requests.Session() as session:
        sources = property_sources(session, through_year=END_YEAR)
    validate_selection(sources)
    manifest = read_manifest(RAW_DIR)
    pinned = manifest[PROPERTY_2025.path]
    existing = [source.path for source in sources if (RAW_DIR / source.path).exists()]
    missing = [source for source in sources if source.path not in existing]
    with ThreadPoolExecutor(max_workers=8) as pool:
        sizes = {}
        for source, size in zip(missing, pool.map(publisher_size, missing)):
            sizes[source.path] = size
    raw_bytes = sum(item.stat().st_size for item in RAW_DIR.rglob("*") if item.is_file())
    with connect() as connection:
        verify_target(connection)
        database_bytes, database_path, work_mem = connection.execute(
            "SELECT pg_database_size(current_database()), current_setting('data_directory'), current_setting('work_mem')"
        ).fetchone()
        relations = connection.execute("""
            SELECT n.nspname || '.' || r.relname, pg_table_size(r.oid), pg_indexes_size(r.oid)
            FROM pg_class AS r JOIN pg_namespace AS n ON n.oid = r.relnamespace
            WHERE (n.nspname, r.relname) IN (('staging', 'price_paid'), ('core', 'fact_transactions'))
        """).fetchall()
    free = disk_usage(RAW_DIR).free
    required = sum(sizes.values()) + SCRATCH_AND_RESERVE_BYTES
    plan = {
        "sources": [asdict(source) for source in sources], "pinned_2025_sha256": pinned["sha256"],
        "existing": existing, "publisher_bytes_pending": sizes,
        "pending_bytes": sum(sizes.values()), "raw_bytes_before": raw_bytes,
        "workspace_free_bytes": free, "database_free_bytes": disk_usage(database_path).free,
        "database_bytes": database_bytes, "work_mem": work_mem,
        "property_relations": {name: {"table_bytes": table, "index_bytes": index}
                               for name, table, index in relations},
        "minimum_free_bytes": required,
    }
    write_json(PLAN, plan)
    print(json.dumps({k: v for k, v in plan.items() if k not in {"sources", "publisher_bytes_pending"}}, indent=2))
    if free < required:
        raise ValueError("Insufficient storage for selected files, profiling scratch and reserve")


def selected_inputs(plan):
    """Return validated Sources and the manifest for a previously recorded plan.

    Reject a changed 2025 checksum so the historical comparison cannot quietly
    switch the initial snapshot after planning.
    """
    sources = [Source(**source) for source in plan["sources"]]
    validate_selection(sources)
    manifest = read_manifest(RAW_DIR)
    if manifest[PROPERTY_2025.path]["sha256"] != plan["pinned_2025_sha256"]:
        raise ValueError("2025 snapshot changed since the historical plan was recorded")
    return sources, manifest


def verified_file(source, manifest):
    """Return a Source's local path after matching its URL, size and SHA-256.

    This connects profiling evidence to the exact published bytes recorded by
    acquisition, rather than trusting a familiar filename alone.
    """
    entry = manifest[source.path]
    path = RAW_DIR / source.path
    if (entry["source_url"] != source.url or path.stat().st_size != entry["size_bytes"]
            or fingerprint(path) != entry["sha256"]):
        raise ValueError(f"Selected snapshot failed verification: {source.path}")
    return path


def download(plan):
    """Acquire pending plan files and write a download/replay resource report.

    Verify existing files first and preserve them on mismatch. Recheck disk space
    because available storage may have changed since the plan was created.
    """
    sources, manifest = selected_inputs(plan)
    pending = []
    for source in sources:
        if (RAW_DIR / source.path).exists():
            verified_file(source, manifest)
        else:
            pending.append(source)
    size_estimates = plan["publisher_bytes_pending"]
    estimated = sum(size_estimates[source.path] for source in pending)
    if disk_usage(RAW_DIR).free < estimated + SCRATCH_AND_RESERVE_BYTES:
        raise ValueError("Insufficient disk space for the pending files and profiling reserve")
    started = perf_counter()
    with requests.Session() as session:
        acquire(session, pending, RAW_DIR, preserve_existing=True)
    manifest = read_manifest(RAW_DIR)
    report = {
        "downloaded_files": len(pending), "reused_files": len(sources) - len(pending),
        "downloaded_bytes": sum(manifest[source.path]["size_bytes"] for source in pending),
        "selected_bytes": sum(manifest[source.path]["size_bytes"] for source in sources),
        "elapsed_seconds": round(perf_counter() - started, 2),
    }
    write_json(OUTPUT / ("download.json" if pending else "download-replay.json"), report)
    print(json.dumps(report, indent=2))


def main():
    """Run the CLI's assess, download or profile operation and return 0 or 1.

    Following downloads uses one profiler so files can be verified as they
    arrive; parallel profiling requires all selected snapshots to be complete.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("assess", "download", "profile"))
    parser.add_argument("--follow-downloads", action="store_true",
                        help="profile files as the downloader verifies them")
    parser.add_argument("--workers", type=int, choices=(1, 2, 3, 4), default=1,
                        help="number of concurrent historical profile workers")
    args = parser.parse_args()
    if args.follow_downloads and args.operation != "profile":
        parser.error("--follow-downloads applies to profile only")
    if args.workers != 1 and (args.operation != "profile" or args.follow_downloads):
        parser.error("Parallel profiling requires completed downloads")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    try:
        if args.operation == "assess":
            assess()
        else:
            plan = json.loads(PLAN.read_text(encoding="utf-8"))
            if args.operation == "download":
                download(plan)
            else:
                from .historical_profile import profile
                profile(plan, follow=args.follow_downloads, workers=args.workers)
    except (AcquisitionError, OSError, ValueError, KeyError, csv.Error, BadZipFile,
            requests.RequestException) as error:
        LOG.error("Historical operation failed: %s", error)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
