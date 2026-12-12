"""Download official source files and record evidence of exactly what was saved.

Files are streamed to temporary paths, checked, and then published alongside a
manifest containing their URL, release, size and SHA-256 checksum. Re-running the
command can reuse verified files instead of downloading the same snapshot again.
"""

import argparse
import csv
import hashlib
import json
import logging
import re
import shutil
import tempfile
import time
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path, PureWindowsPath
from urllib.parse import urlsplit
from zipfile import BadZipFile, ZipFile

import requests
from filelock import FileLock, Timeout

from .config import (
    ARCHIVE_PAGE, CPIH, POSTCODES, PROPERTY_2025, PROPERTY_HOSTS,
    RAW_DIR, YEARLY_PAGE, Source,
)

LOG = logging.getLogger(__name__)
CHUNK_SIZE = 1024 * 1024
TIMEOUT = (15, 60)
ATTEMPTS = 3


class AcquisitionError(Exception):
    """Signal that a source could not be safely acquired or validated."""


class PropertyLinks(HTMLParser):
    """Collect filename-to-URL mappings from the official property listing HTML."""

    def __init__(self):
        """Start an empty link catalogue for one publisher page."""
        super().__init__()
        self.urls = {}

    def handle_starttag(self, tag, attrs):
        """Inspect an HTML tag and retain recognized absolute Price Paid CSV links.

        Restricting hosts and filenames keeps unrelated page links out of the
        source catalogue used by the downloader.
        """
        url = dict(attrs).get("href") or ""
        if tag != "a" or not url.startswith(("https://", "http://")):
            return
        parts = urlsplit(url)
        name = parts.path.rsplit("/", 1)[-1]
        if parts.hostname in PROPERTY_HOSTS and re.fullmatch(
            r"pp-\d{4}(?:-part[12])?\.csv", name
        ):
            self.urls[name] = url


def retry(operation, label):
    """Call a no-argument operation and return its result, retrying temporary errors.

    ``label`` identifies the work in logs. A bounded exponential delay gives the
    publisher time to recover; permanent HTTP errors fail immediately.
    """
    for attempt in range(1, ATTEMPTS + 1):
        try:
            return operation()
        except (AcquisitionError, requests.RequestException) as error:
            response = getattr(error, "response", None)
            if response is not None:
                status = response.status_code
                # A missing/forbidden URL will not improve by repeating it.
                if status not in (408, 429) and status < 500:
                    raise
            if attempt == ATTEMPTS:
                raise
            delay = 2 ** (attempt - 1)
            LOG.warning("%s failed (%s). Retrying in %s seconds", label, error, delay)
            time.sleep(delay)


def property_sources(session, year=None, *, through_year=None):
    """Return Source objects for a requested year or a complete range from 1995.

    ``session`` reads official listing pages; ``through_year`` caps a range.
    Prefer one whole file or both split parts, never overlapping selections.
    The existing 2025 URL stays pinned for reproducible initial-load comparisons.
    """
    if year == 2025:
        return [PROPERTY_2025]
    urls = {}
    pages = (ARCHIVE_PAGE, YEARLY_PAGE) if year is None else (
        ARCHIVE_PAGE if year < 2018 else YEARLY_PAGE,
    )
    for page in pages:
        def read_page():
            """Fetch the current listing page and return its recognized CSV links."""
            with session.get(page, timeout=TIMEOUT) as response:
                response.raise_for_status()
                parser = PropertyLinks()
                parser.feed(response.text)
                return parser.urls

        urls.update(retry(read_page, page))
    if not urls:
        raise AcquisitionError("No property CSV links found in the official listings")
    last_year = max(int(name[3:7]) for name in urls)
    years = [year] if year is not None else range(1995, (through_year or last_year) + 1)
    sources = []
    for selected in years:
        complete = f"pp-{selected}.csv"
        parts = [f"pp-{selected}-part{part}.csv" for part in (1, 2)]
        # The published 2023 complete link is listed at the same size as part 1.
        if all(name in urls for name in parts) and (selected == 2023 or complete not in urls):
            names = parts
        elif complete in urls:
            names = [complete]
        else:
            raise AcquisitionError(f"No complete published CSV coverage for {selected}")
        for name in names:
            sources.append(Source(urls[name], f"price_paid/{name}", "price_paid", str(selected)))
    return sources


def fingerprint(path):
    """Return the SHA-256 hex digest of a local file without loading it all.

    File size alone cannot detect changed bytes, so the manifest uses this
    checksum to establish whether a saved snapshot is still the same file.
    """
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def validate(path, source):
    """Check a downloaded path against its Source format; return nothing on success.

    ZIP integrity and expected contents catch corrupt archives. CSV signatures
    catch wrong downloads such as an HTML error page before a file is published.
    Full row-level quality checks belong to the profiling and cleaning stages.
    """
    if source.dataset == "postcodes":
        try:
            with ZipFile(path) as archive:
                names = [name.lower() for name in archive.namelist()]
                if not any(name.endswith(".csv") for name in names) or not any(
                    "user guide" in name.replace("_", " ").replace("-", " ")
                    and name.endswith(".pdf") for name in names
                ):
                    raise AcquisitionError("Postcode ZIP is missing CSV data or the user guide")
                if archive.testzip() is not None:
                    raise AcquisitionError("Postcode ZIP failed its integrity check")
        except BadZipFile as error:
            raise AcquisitionError("Invalid postcode ZIP") from error
        return
    try:
        # CPIH may include a BOM; Latin-1 permits all raw property bytes here.
        encoding = "utf-8-sig" if source.dataset == "cpih" else "latin-1"
        with path.open(encoding=encoding, newline="") as stream:
            rows = csv.reader(stream, strict=True)
            first = next(rows, [])
            if source.dataset == "cpih":
                valid = (
                    len(first) == 2 and first[0] == "Title" and "CPIH" in first[1]
                    and any(row and row[0] == "2026 MAR" and len(row) == 2
                            and re.fullmatch(r"\d+(?:\.\d+)?", row[1]) for row in rows)
                )
            else:
                valid = len(first) == 16 and first[1].isdigit() and first[2].startswith(source.release + "-")
    except (csv.Error, UnicodeError) as error:
        raise AcquisitionError(f"Invalid CSV for {source.path}") from error
    if not valid:
        raise AcquisitionError(f"Unexpected data in {source.path}")


def download(session, source, destination):
    """Save one Source at destination and return its provenance manifest entry.

    Stream chunks to bound memory, hash the bytes while writing, and verify the
    transfer length when supplied. Only a validated temporary file replaces the
    final path, so readers cannot mistake a partial download for a snapshot.
    """
    temporary = destination.with_suffix(destination.suffix + ".part")
    try:
        with session.get(
            source.url, stream=True, timeout=TIMEOUT, headers={"Accept-Encoding": "identity"}
        ) as response:
            response.raise_for_status()
            if response.status_code != 200:
                raise AcquisitionError(f"Expected HTTP 200, received {response.status_code}")
            length = response.headers.get("Content-Length", "")
            encoded = response.headers.get("Content-Encoding", "identity").lower() != "identity"
            # Compressed response lengths describe transport bytes, not saved bytes.
            expected = int(length) if length.isascii() and length.isdecimal() and not encoded else None
            if expected is None and source.dataset != "postcodes" and not (
                "chunked" in response.headers.get("Transfer-Encoding", "").lower()
            ):
                raise AcquisitionError("CSV response has no verifiable transfer length")
            digest = hashlib.sha256()
            size = 0
            last_report = time.monotonic()
            LOG.info("Downloading %s", source.path)
            with temporary.open("wb") as stream:
                for chunk in response.iter_content(chunk_size=CHUNK_SIZE):
                    stream.write(chunk)
                    digest.update(chunk)
                    size += len(chunk)
                    if time.monotonic() - last_report >= 2:
                        total = f" / {expected:,} bytes ({size / expected:.0%})" if expected else ""
                        LOG.info("%s: %s bytes%s", source.path, f"{size:,}", total)
                        last_report = time.monotonic()
            if not size or (expected is not None and size != expected):
                raise AcquisitionError(f"Incomplete response: received {size} bytes, expected {expected}")
            validate(temporary, source)
            temporary.replace(destination)
            LOG.info("Validated %s (%s bytes)", source.path, f"{size:,}")
            return {
                "dataset": source.dataset,
                "release": source.release,
                "source_url": source.url,
                "resolved_url": response.url,
                "downloaded_at": datetime.now(timezone.utc).isoformat(),
                "size_bytes": size,
                "sha256": digest.hexdigest(),
            }
    finally:
        temporary.unlink(missing_ok=True)


def write_manifest(path, manifest):
    """Write the manifest dictionary as complete JSON at path.

    Replacing a temporary file on the same volume prevents readers from seeing
    half-written provenance while the downloader records completed files.
    """
    temporary = path.with_suffix(".json.part")
    temporary.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    temporary.replace(path)


def extract_postcodes(archive_path, entry, raw_dir):
    """Extract a verified postcode ZIP and return relative-path/checksum mappings.

    ``entry`` supplies the archive checksum for a snapshot-specific directory.
    Reuse matching extracted files; otherwise stage a complete replacement and
    reject archive paths that could escape the extraction directory.
    """
    output = archive_path.parent / f"onspd-may-2026-{entry['sha256']}"
    previous = entry.get("extracted", {})
    if previous and all(
        (raw_dir / path).is_file() and fingerprint(raw_dir / path) == digest
        for path, digest in previous.items()
    ):
        return previous
    LOG.info("Extracting %s", archive_path.name)
    extracted = {}
    with tempfile.TemporaryDirectory(prefix="extract-", dir=archive_path.parent) as stage:
        staging = Path(stage) / "contents"
        staging.mkdir()
        with ZipFile(archive_path) as archive:
            for member in archive.infolist():
                # Treat Windows separators and drive names as paths even on macOS.
                name = PureWindowsPath(member.filename)
                if name.anchor or not name.parts or any(
                    part == ".." or part.endswith((" ", ".")) or ":" in part
                    or PureWindowsPath(part).is_reserved() for part in name.parts
                ):
                    raise AcquisitionError("Unsafe path in postcode ZIP")
                target = staging.joinpath(*name.parts)
                if member.is_dir():
                    target.mkdir(parents=True, exist_ok=True)
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(member) as source, target.open("xb") as destination:
                    shutil.copyfileobj(source, destination, length=CHUNK_SIZE)
                relative_path = (output / target.relative_to(staging)).relative_to(raw_dir)
                extracted[relative_path.as_posix()] = fingerprint(target)
        if output.exists():
            shutil.rmtree(output)
        staging.rename(output)
    return extracted


def acquire(session, sources, raw_dir, *, preserve_existing=False):
    """Acquire Sources into raw_dir and update the manifest after each success.

    Matching URL, size and checksum allow a safe replay. ``preserve_existing``
    makes a mismatch an error instead of replacing a historical local snapshot.
    A file lock keeps concurrent downloaders from overwriting each other's work.
    """
    raw_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = raw_dir / "manifest.json"
    with FileLock(raw_dir / ".acquisition.lock", timeout=0):
        if manifest_path.exists():
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        else:
            manifest = {}
        for source in sources:
            destination = raw_dir / source.path
            destination.parent.mkdir(parents=True, exist_ok=True)
            entry = manifest.get(source.path, {})
            if (
                entry.get("source_url") == source.url and destination.is_file()
                and destination.stat().st_size == entry.get("size_bytes")
                and fingerprint(destination) == entry.get("sha256")
            ):
                LOG.info("Skipping validated %s", source.path)
            else:
                if preserve_existing and destination.exists():
                    raise AcquisitionError(f"Existing file failed validation and was preserved: {source.path}")
                entry = retry(lambda: download(session, source, destination), source.path)
                manifest[source.path] = entry
                write_manifest(manifest_path, manifest)
            if source.dataset == "postcodes":
                extracted = extract_postcodes(destination, entry, raw_dir)
                if extracted != entry.get("extracted"):
                    entry["extracted"] = extracted
                    write_manifest(manifest_path, manifest)


def main(argv=None):
    """Acquire the CLI-selected sources and return 0 for success or 1 for failure.

    ``argv`` can supply arguments in tests; None uses the process command line.
    Without flags, download the pinned 2025 property, CPIH and postcode sources.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument("--year", type=int, help="download only this property year")
    selection.add_argument("--all", action="store_true", help="download all years and both ONS datasets")
    args = parser.parse_args(argv)
    if args.year is not None and args.year < 1995:
        parser.error("--year must be 1995 or later")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    try:
        with requests.Session() as session:
            if args.year is not None:
                sources = property_sources(session, args.year)
            elif args.all:
                sources = [*property_sources(session), CPIH, POSTCODES]
            else:
                sources = [PROPERTY_2025, CPIH, POSTCODES]
            acquire(session, sources, RAW_DIR)
    except (AcquisitionError, requests.RequestException, OSError, ValueError, BadZipFile, Timeout) as error:
        LOG.error("Acquisition failed: %s", error)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
