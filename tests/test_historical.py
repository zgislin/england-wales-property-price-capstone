"""Protect complete historical selection and serial/parallel duplicate evidence.

All inputs are temporary fixtures: no historical files are downloaded and no
database is needed to validate selection, preservation or aggregation behavior.
"""

import csv
from unittest.mock import Mock

import pytest

from src.config import PROPERTY_2025, Source
from src.historical import validate_selection
from src.historical_profile import profile_files, profile_parallel
from src.ingest import AcquisitionError, acquire

HOST = PROPERTY_2025.url.rsplit("/", 1)[0]


def source(year, part=""):
    """Return an official-shaped Source fixture for a year and optional part suffix."""
    name = f"pp-{year}{part}.csv"
    return Source(f"{HOST}/{name}", f"price_paid/{name}", "price_paid", str(year))


def test_snapshot_selection_requires_exclusive_complete_coverage():
    """Require every planned year exactly once, with whole files or complete pairs."""
    selection = [source(year) for year in range(1995, 2026)]
    validate_selection(selection)
    split = [source(1995, "-part1"), source(1995, "-part2"), *selection[1:]]
    validate_selection(split)
    for bad in ([selection[0], *split], split[1:], [*selection, source(2026)]):
        with pytest.raises(ValueError):
            validate_selection(bad)


def test_existing_unverified_file_is_preserved(tmp_path):
    """Historical preservation must fail before overwriting an unverified local file."""
    destination = tmp_path / PROPERTY_2025.path
    destination.parent.mkdir()
    destination.write_bytes(b"existing local data")
    session = Mock()
    with pytest.raises(AcquisitionError, match="preserved"):
        acquire(session, [PROPERTY_2025], tmp_path, preserve_existing=True)
    assert destination.read_bytes() == b"existing local data"
    session.get.assert_not_called()


def test_multiple_years_and_overlapping_split_records(tmp_path):
    """Find cross-file overlap and give identical results across profiling workers."""
    first = ["{42C129E4-C259-60A9-E063-4804A8C0C25D}", "100", "1995-06-01 00:00",
             "SW1A 1AA", "D", "N", "F", "1", "", "", "", "", "", "", "A", "A"]
    second = first.copy()
    second[0] = "{42C129E4-C259-60A9-E063-4804A8C0C25E}"
    next_year = first.copy()
    next_year[1:4] = ["101", "1996-07-01 00:00", ""]
    inputs = []
    for year, filename, rows in (
        (1995, "pp-1995-part1.csv", [first, first]),
        (1995, "pp-1995-part2.csv", [second]),
        (1996, "pp-1996.csv", [next_year, next_year[:2]]),
    ):
        path = tmp_path / filename
        with path.open("w", newline="", encoding="utf-8") as stream:
            csv.writer(stream).writerows(rows)
        inputs.append((year, path))
    result = profile_files(inputs, {"SW1A1AA"}, {"1995-06"}, tmp_path)
    assert result["years"][1995]["counts"]["rows"] == 3
    assert result["years"][1995]["median_price"] == 100
    assert result["years"][1996]["counts"]["invalid_records"] == 1
    assert result["years"][1996]["cpih_match_pct"] == 0
    assert result["files"]["pp-1995-part1.csv"]["duplicate_id_excess"] == 1
    assert result["identifiers"]["cross_file_distinct_keys"] == 1
    assert result["payloads"]["cross_file_distinct_keys"] == 1
    assert profile_parallel(inputs, {"SW1A1AA"}, {"1995-06"}, tmp_path, 2) == result
