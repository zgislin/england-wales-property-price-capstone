"""Protect acquisition integrity using small fixtures and simulated HTTP only.

These tests check resumable downloads, provenance and archive handling without
requesting real publisher data or changing the project's saved snapshots.
"""

import io
import json
from unittest.mock import Mock
from zipfile import ZipFile

import pytest
import requests

from src import ingest
from src.config import CPIH, POSTCODES, PROPERTY_2025


class Response:
    """Provide the small subset of requests.Response used by acquisition tests."""

    def __init__(self, content=b"", *, length=None, text="", interrupted=False):
        """Set payload/header fixtures, optionally simulating truncation or a drop."""
        self.content = content
        self.headers = {"Content-Length": str(len(content) if length is None else length)}
        self.status_code = 200
        self.url = "https://example.test/download"
        self.text = text
        self.interrupted = interrupted

    def __enter__(self):
        """Return the fake response for the downloader's context manager."""
        return self

    def __exit__(self, *args):
        """Leave exceptions unsuppressed so retry and failure paths are exercised."""
        return False

    def raise_for_status(self):
        """Represent HTTP success; these fixtures test content and transfer errors."""

    def iter_content(self, chunk_size):
        """Yield two byte chunks, optionally raising between them to mimic a drop."""
        yield self.content[:8]
        if self.interrupted:
            raise requests.ConnectionError("Disconnected")
        yield self.content[8:]


@pytest.fixture(autouse=True)
def skip_retry_wait(monkeypatch):
    """Replace retry sleep in every test so failure scenarios stay fast/offline."""
    monkeypatch.setattr(ingest.time, "sleep", lambda seconds: None)


PROPERTY_ROW = b"{id},200000,2025-03-01 00:00,SW1A 1AA,D,N,F,1,,Street,,Town,District,County,A,A\n"


def test_streams_property_and_skips_valid_copy(tmp_path):
    """Reuse matching bytes but re-download same-size changes detected by SHA-256."""
    session = Mock()
    session.get.return_value = Response(PROPERTY_ROW)
    ingest.acquire(session, [PROPERTY_2025], tmp_path)
    ingest.acquire(session, [PROPERTY_2025], tmp_path)
    session.get.assert_called_once()
    assert session.get.call_args.kwargs["stream"] is True
    target = tmp_path / PROPERTY_2025.path
    assert target.read_bytes() == PROPERTY_ROW
    entry = json.loads((tmp_path / "manifest.json").read_text())[PROPERTY_2025.path]
    assert entry["sha256"] == ingest.fingerprint(target)
    assert entry["size_bytes"] == len(PROPERTY_ROW)
    assert entry["source_url"] == PROPERTY_2025.url
    assert entry["downloaded_at"].endswith("+00:00")
    target.write_bytes(PROPERTY_ROW.replace(b"200000", b"900000"))
    ingest.acquire(session, [PROPERTY_2025], tmp_path)
    assert session.get.call_count == 2
    assert target.read_bytes() == PROPERTY_ROW


def test_retry_after_disconnect(tmp_path):
    """A dropped stream must restart cleanly and leave no partial published file."""
    session = Mock()
    session.get.side_effect = [Response(PROPERTY_ROW, interrupted=True), Response(PROPERTY_ROW)]
    ingest.acquire(session, [PROPERTY_2025], tmp_path)
    assert session.get.call_count == 2
    assert (tmp_path / PROPERTY_2025.path).read_bytes() == PROPERTY_ROW
    assert not list(tmp_path.rglob("*.part"))


@pytest.mark.parametrize("response", [
    Response(PROPERTY_ROW, length=len(PROPERTY_ROW) + 10),
    Response(b"<html>Temporary error</html>"),
])
def test_invalid_download_is_never_published(tmp_path, response):
    """Wrong lengths and error-page payloads must never gain a final file/manifest."""
    session = Mock()
    session.get.return_value = response
    with pytest.raises(ingest.AcquisitionError):
        ingest.acquire(session, [PROPERTY_2025], tmp_path)
    assert session.get.call_count == ingest.ATTEMPTS
    assert not (tmp_path / PROPERTY_2025.path).exists()
    assert not (tmp_path / "manifest.json").exists()
    assert not list(tmp_path.rglob("*.part"))


def test_preserves_full_cpih_csv(tmp_path):
    """Acquisition must retain annual/quarterly CPIH rows for source provenance."""
    data = b'"Title","CPIH INDEX"\n"2025","138.0"\n"2026 Q1","140.0"\n"2026 MAR","140.8"\n'
    session = Mock()
    session.get.return_value = Response(data)
    ingest.acquire(session, [CPIH], tmp_path)
    assert (tmp_path / CPIH.path).read_bytes() == data


def postcode_zip(extra=None):
    """Return minimal postcode ZIP bytes, optionally adding an unsafe member path."""
    data = io.BytesIO()
    with ZipFile(data, "w") as archive:
        archive.writestr("Data/postcodes.csv", "pcd\nSW1A 1AA\n")
        archive.writestr("Documents/ONSPD User Guide.pdf", b"%PDF")
        if extra:
            archive.writestr(extra, "unexpected")
    return data.getvalue()


def test_zip_is_preserved_and_missing_extraction_is_repaired(tmp_path):
    """Repair missing extracted files from verified ZIP bytes without downloading."""
    session = Mock()
    data = postcode_zip()
    session.get.return_value = Response(data)
    ingest.acquire(session, [POSTCODES], tmp_path)
    assert (tmp_path / POSTCODES.path).read_bytes() == data
    target = next(tmp_path.rglob("postcodes.csv"))
    target.unlink()
    ingest.acquire(session, [POSTCODES], tmp_path)
    assert target.read_text() == "pcd\nSW1A 1AA\n"
    assert next(tmp_path.rglob("ONSPD User Guide.pdf")).read_bytes() == b"%PDF"
    session.get.assert_called_once()


def test_zip_cannot_escape_output(tmp_path):
    """Reject path traversal before any staged archive contents are published."""
    session = Mock()
    session.get.return_value = Response(postcode_zip("../outside.txt"))
    with pytest.raises(ingest.AcquisitionError, match="Unsafe path"):
        ingest.acquire(session, [POSTCODES], tmp_path)
    assert not list(tmp_path.rglob("outside.txt"))
    assert not list(tmp_path.rglob("postcodes.csv"))


def test_year_selection_uses_published_links(tmp_path):
    """Select both published split parts in order and keep the pinned 2025 URL."""
    session = Mock()
    host = "http://prod.publicdata.landregistry.gov.uk.s3-website-eu-west-1.amazonaws.com"
    session.get.return_value = Response(text="".join(
        f'<a href="{host}/pp-1995-part{part}.csv">CSV</a>' for part in (2, 1)
    ))
    selected = ingest.property_sources(session, 1995)
    assert [item.path for item in selected] == [
        "price_paid/pp-1995-part1.csv", "price_paid/pp-1995-part2.csv",
    ]
    session.get.assert_called_once_with(ingest.ARCHIVE_PAGE, timeout=ingest.TIMEOUT)
    assert ingest.property_sources(session, 2025) == [PROPERTY_2025]


def test_all_requires_contiguous_coverage():
    """A missing year must fail instead of silently creating an incomplete history."""
    session = Mock()
    host = PROPERTY_2025.url.rsplit("/", 1)[0]
    session.get.side_effect = [
        Response(text=f'<a href="{host}/pp-1995.csv">CSV</a>'),
        Response(text=f'<a href="{host}/pp-1997.csv">CSV</a>'),
    ]
    with pytest.raises(ingest.AcquisitionError, match="1996"):
        ingest.property_sources(session)
