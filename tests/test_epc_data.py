"""Keep EPC matches tied to the right flat, sale date and reviewed release."""

import csv
import sqlite3
from datetime import date
from decimal import Decimal

import pytest

from src.dashboard_data import DashboardDataError
from src.epc_data import certificate, import_certificates, match_certificate


def test_single_address_column_is_usable_without_numbered_address_fields():
    """Some authorised exports combine the recorded address into one CSV field."""
    result = certificate({"POSTCODE": "LS1 1AA", "ADDRESS": "FLAT 1, 1 A STREET",
                          "INSPECTION_DATE": "2020-01-01", "TOTAL_FLOOR_AREA": "75"})
    assert result is not None and result[1] == "FLAT 1 1 A STREET"
    assert certificate({"POSTCODE": "LS1 1AA", "ADDRESS": "1 A STREET",
                        "LODGEMENT_DATE": "2020-01-01", "TOTAL_FLOOR_AREA": "75"}) is None


def epc_csv(path, rows):
    """Write a miniature government-shaped download without real household data."""
    fields = ["LMK_KEY", "POSTCODE", "ADDRESS1", "ADDRESS2", "INSPECTION_DATE", "TOTAL_FLOOR_AREA", "CURRENT_ENERGY_RATING"]
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for identifier, unit, inspected, area, rating in rows:
            writer.writerow(dict(zip(fields, (identifier, "LS1 1AA", unit, "1 A STREET", inspected, area, rating))))


def test_temporal_exact_match_keeps_flats_separate_and_ignores_later_renovations(tmp_path):
    """An old sale uses an earlier matching certificate rather than today's floor area."""
    source, cache = tmp_path / "source.csv", tmp_path / "index.sqlite"
    epc_csv(source, [
        ("one", "FLAT 1", "2020-01-01", "75", "C"),
        ("two", "FLAT 2", "2020-01-01", "95", "B"),
        ("later", "FLAT 1", "2026-01-01", "110", "A"),
        ("invalid", "FLAT 1", "2021-01-01", "0", "C"),
    ])
    metadata = import_certificates(source, "release-one", cache)
    assert metadata["indexed_certificates"] == 3 and metadata["unusable_rows"] == 1
    result = match_certificate("release-one", "ls11aa", ("1", "Flat 1", "A Street"), date(2025, 1, 1), cache)
    assert result["certificate_id"] == "one" and result["floor_area_m2"] == Decimal(75)
    flat_two = match_certificate("release-one", "LS11AA", ("1", "FLAT 2", "A STREET"), date(2025, 1, 1), cache)
    assert flat_two["floor_area_m2"] == 95
    assert match_certificate("release-one", "LS11AA", ("1", "FLAT 3", "A STREET"), date(2025, 1, 1), cache) is None
    assert match_certificate("release-one", "LS11AA", ("1", "FLAT 1", "A STREET"), date(2019, 1, 1), cache) is None
    with pytest.raises(DashboardDataError, match="different release"):
        match_certificate("release-two", "LS11AA", ("1", "FLAT 1", "A STREET"), date(2025, 1, 1), cache)


def test_conflicting_certificates_are_unavailable_and_bad_import_preserves_previous_index(tmp_path):
    """A tie with different measurements is uncertain, not an arbitrary chosen size."""
    source, cache = tmp_path / "source.csv", tmp_path / "index.sqlite"
    epc_csv(source, [("one", "FLAT 1", "2020-01-01", "75", "C"), ("two", "FLAT 1", "2020-01-01", "80", "C")])
    import_certificates(source, "release", cache)
    assert match_certificate("release", "LS11AA", ("1", "FLAT 1", "A STREET"), date(2025, 1, 1), cache) is None
    before = cache.read_bytes()
    source.write_text("not,an,epc\n1,2,3\n", encoding="utf-8")
    with pytest.raises(ValueError, match="CSV needs"):
        import_certificates(source, "release", cache)
    assert cache.read_bytes() == before
    assert not cache.with_suffix(".sqlite.part").exists()


def test_equivalent_floor_area_formats_do_not_create_ambiguity(tmp_path):
    """CSV representations 75 and 75.0 describe the same measurement."""
    source, cache = tmp_path / "source.csv", tmp_path / "index.sqlite"
    epc_csv(source, [("one", "FLAT 1", "2020-01-01", "75", "C"), ("two", "FLAT 1", "2020-01-01", "75.0", "C")])
    import_certificates(source, "release", cache)
    result = match_certificate("release", "LS11AA", ("1", "FLAT 1", "A STREET"), date(2025, 1, 1), cache)
    assert result["floor_area_m2"] == 75


def test_repeated_certificate_id_cannot_silently_replace_a_different_measurement(tmp_path):
    """A conflicting duplicate certificate must leave the previous reviewed index intact."""
    source, cache = tmp_path / "source.csv", tmp_path / "index.sqlite"
    epc_csv(source, [("one", "FLAT 1", "2020-01-01", "75", "C")])
    import_certificates(source, "release", cache)
    before = cache.read_bytes()
    epc_csv(source, [("one", "FLAT 1", "2020-01-01", "75", "C"), ("one", "FLAT 1", "2020-01-01", "80", "C")])
    with pytest.raises(sqlite3.IntegrityError, match="Conflicting measurements"):
        import_certificates(source, "release", cache)
    assert cache.read_bytes() == before
