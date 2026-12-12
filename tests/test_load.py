"""Exercise cleaning rules, COPY lineage and snapshot replay without a database."""

from datetime import date
from decimal import Decimal
from unittest.mock import MagicMock, Mock

import pytest

from src.clean import POSTCODE_FIELDS, PostcodeCleaner, monthly_cpih, postcode_parts, property_values
from src.load import SOURCES, select_snapshots, source_rows, stage
from src.profile import month_span


def test_property_preserves_extreme_category_b_and_normalizes_postcode():
    """Retain valid extreme sales and category lineage while rejecting zero prices."""
    row = ["{42C129E4-C259-60A9-E063-4804A8C0C25D}", "793020000", "2025-05-01 00:00",
           " sw1a  1aa ", "O", "N", "F", "1", "", "", "", "", "", "", "B", "C"]
    _, day, price, key = property_values(row)
    assert (day, price, key, row[14:]) == (date(2025, 5, 1), 793020000, "SW1A1AA", ["B", "C"])
    row[1] = "0"
    with pytest.raises(ValueError, match="positive"):
        property_values(row)


def test_monthly_cpih_keeps_precision_and_rejects_a_gap():
    """Keep decimal precision and require one CPIH value per reporting month."""
    labels = "JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split()
    rows = [("CDID", "L522"), ("Release date", "18-11-2026"), ("1995", "64.0"), ("1995 Q1", "64.0")]
    for period in month_span(date(1995, 1, 1), date(2026, 3, 1)):
        rows.append((f"{period[:4]} {labels[int(period[-2:]) - 1]}", "140.800"))
    monthly, metadata = monthly_cpih(rows)
    assert len(monthly) == 375
    assert monthly[date(2026, 3, 1)].as_tuple() == Decimal("140.800").as_tuple()
    assert metadata["Release date"] == "18-11-2026"
    with pytest.raises(ValueError, match="gaps"):
        monthly_cpih(rows[:4] + rows[5:])
    with pytest.raises(ValueError, match="Duplicate"):
        monthly_cpih(rows + [rows[-1]])


def test_postcode_cleaner_keeps_terminated_keys_and_resolves_official_names():
    """Keep historical postcode joins without accepting contradictory source keys."""
    cleaner = PostcodeCleaner({"CTRY": {"W92000004": "Wales"}, "RGN": {}, "LAD": {"W06": "Cardiff"}})
    row = [""] * len(POSTCODE_FIELDS)
    row[:5] = ["CF10AA", "CF1  0AA", "CF1 0AA", "200101", "202003"]
    row[7], row[16], row[17] = "W06", "W92000004", "W99999999"
    assert cleaner.clean(row) == (
        "CF10AA", date(2001, 1, 1), date(2020, 3, 1),
        "Wales", "Wales", "Cardiff", ("CF", "CF1", "CF1 0"),
    )
    assert postcode_parts("NPT0AE") == (None, None, None)
    row[0] = "different"
    with pytest.raises(ValueError, match="disagree"):
        cleaner.clean(row)


def test_source_rows_reports_bad_width(tmp_path):
    """Identify the failing logical CSV record after excluding the header."""
    path = tmp_path / "test.csv"
    path.write_text("first,second\nok,fine\nbad\n", encoding="utf-8")
    rows = source_rows(path, ["first", "second"], header=True)
    assert next(rows) == ["ok", "fine"]
    with pytest.raises(ValueError, match="record 2"):
        next(rows)


def test_staging_copy_keeps_lineage_and_empty_source_values():
    """Preserve blank raw values and one-based row lineage through streaming COPY."""
    connection = MagicMock()
    writer = connection.cursor.return_value.__enter__.return_value.copy.return_value.__enter__.return_value
    assert stage(connection, "cpih", ["label", "value"], 42, iter([["Title", "L522"], ["PreUnit", ""]])) == 2
    assert [call.args[0] for call in writer.write_row.call_args_list] == [
        (42, 1, "Title", "L522"), (42, 2, "PreUnit", ""),
    ]


def test_existing_snapshot_set_is_replayed_only_if_it_matches():
    """Make exact replay idempotent while rejecting a changed checksum at the same path."""
    connection = Mock()
    manifest = {source.path: {"sha256": "same"} for source in SOURCES.values()}
    connection.execute.return_value.fetchall.return_value = [
        (dataset, source.path, "same", i) for i, (dataset, source) in enumerate(SOURCES.items(), 1)
    ]
    ids, replay = select_snapshots(connection, manifest, "18-11-2026")
    assert replay and len(ids) == 3
    connection.execute.assert_called_once()
    manifest[SOURCES["PRICE_PAID"].path]["sha256"] = "revised"
    with pytest.raises(ValueError, match="different or partial"):
        select_snapshots(connection, manifest, "18-11-2026")
