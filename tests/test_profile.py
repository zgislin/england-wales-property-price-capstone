"""Protect source-quality and join arithmetic using small local CSV/ZIP fixtures.

The cases deliberately retain malformed values and duplicate keys so a profile
cannot accidentally hide quality issues by filtering or overwriting them.
"""

import csv
from collections import Counter
from zipfile import ZipFile

import pytest

from src.profile import (
    POSTCODE_MEMBER, Columns, batches, integer, join_counts, postcode_key,
    price_summary, profile_cpih, profile_postcodes, profile_property,
)


def write_rows(path, rows):
    """Write supplied rows as newline-aware UTF-8 CSV at a temporary test path."""
    with path.open("w", encoding="utf-8", newline="") as stream:
        csv.writer(stream).writerows(rows)


def test_missing_and_invalid_values_are_counted():
    """Separate blank text from invalid numbers and reject shifted CSV columns."""
    columns = Columns(["amount"], {"amount": integer})
    columns.add([["  "], ["nonnumeric"], ["20"], ["10"], ["20"]])
    assert columns.result()["fields"]["amount"] == {
        "missing": 1, "missing_pct": 20.0, "distinct_nonblank": 3,
        "invalid_nonblank": 1, "range": ["10", "20"],
    }
    with pytest.raises(ValueError, match="record 1"):
        list(batches(iter([["1", "extra"]]), 1, "sample"))


def test_cpih_counts_month_gaps_duplicates_and_metadata(tmp_path):
    """Keep duplicate months visible and report gaps without treating metadata as data."""
    path = tmp_path / "index.csv"
    write_rows(path, [
        ["Title", "CPIH"], ["CDID", "L522"], ["Important notes", ""],
        ["1995", "66.6"], ["1995 Q1", "66.3"],
        ["1995 JAN", "65"], ["1995 JAN", "65"], ["1995 MAR", "66"],
    ])
    result, lookup = profile_cpih(path)
    assert result["frequencies"] == {"metadata": 3, "annual": 1, "quarterly": 1, "monthly": 3}
    assert result["missing_months_from_1995"] == ["1995-02"]
    assert result["duplicate_month_excess"] == result["exact_duplicate_excess"] == 1
    assert result["fields"]["value"]["missing"] == 1
    assert len(lookup["1995-01"]) == 2


def test_duplicate_ids_and_exact_property_rows_are_separate(tmp_path):
    """A changed row with a reused ID is a key conflict, not an exact duplicate."""
    path = tmp_path / "property.csv"
    row = ["{42C129E4-C259-60A9-E063-4804A8C0C25D}", "100", "2025-01-01 00:00",
           " sw1a 1aa ", "D", "N", "F", "1", "", "STREET", "", "TOWN", "DIST", "COUNTY", "A", "A"]
    conflict = row.copy()
    conflict[1:4] = ["0", "2024-01-01 00:00", ""]
    write_rows(path, [row, row, conflict])
    result, keys, missing_cpi = profile_property(path, {"2025-01": [1]}, 2025)
    assert result["rows"] == 3
    assert result["duplicate_id_excess"] == 2
    assert result["exact_duplicate_excess"] == 1
    assert result["issues"]["outside_expected_year"] == 1
    assert result["issues"]["postcode_noncanonical_format"] == 2
    assert result["zero_prices"] == 1
    assert keys == {"SW1A1AA": 2, "": 1}
    assert missing_cpi == {"": 1}


def test_postcode_formats_and_current_terminated_multiplicity(tmp_path):
    """Normalize postcode padding while retaining current/ended lookup multiplicity."""
    path = tmp_path / "directory.zip"
    with ZipFile(path, "w") as archive:
        archive.writestr(POSTCODE_MEMBER, (
            "pcd7,pcd8,pcds,dointr,doterm,ctry25cd,rgn25cd,gridind,lat,long\n"
            "SW1A1AA,SW1A 1AA,SW1A 1AA,200001,,E92000001,E12000007,1,51.5,-0.1\n"
            "SW1A1AA,SW1A 1AA,SW1A 1AA,200001,202501,E92000001,E12000007,1,51.5,-0.1\n"
        ))
    with ZipFile(path) as archive:
        result, matched, ew, current, terminated = profile_postcodes(archive, {"SW1A1AA"})
    assert result["duplicate_keys"] == 1
    assert result["exact_duplicate_excess"] == 0
    assert result["issues"]["pcds_format_mismatch"] == 0
    assert matched == ew == {"SW1A1AA": 2}
    assert current == terminated == {"SW1A1AA": 1}


def test_join_counts_null_unmatched_and_many_to_many():
    """Blank keys never match, while repeated keys multiply hypothetical join rows."""
    assert postcode_key(" sw1a\t1aa ") == "SW1A1AA"
    result = join_counts({"A": 3, "B": 2, "C": 1, "": 4}, {"A": 2, "B": 1, "": 9})
    assert result["matched_rows"] == 5
    assert result["unmatched_nonblank_keys"] == 1
    assert result["inner_join_rows"] == 8
    assert result["left_join_rows"] == 13
    assert result["many_to_many_keys"] == 1
    assert result["blank_or_invalid_left_rows"] == 4


def test_price_distribution_uses_frequencies():
    """Repeated prices must carry their full row weight in percentiles and the mean."""
    result = price_summary(Counter({10: 2, 20: 1, 100: 1}))
    assert (result["p50"], result["p99"], result["mean"]) == (10, 100, 35)
