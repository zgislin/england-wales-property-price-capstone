"""Protect address identity and bounded paging without needing PostgreSQL.

The optional live check is explicit because it reads the large local dataset.
Mocks check that invalid searches never open a connection and values stay bound.
"""

import os
from time import perf_counter
from unittest.mock import MagicMock

import pytest

from src import property_sales as homes


@pytest.mark.parametrize(("value", "expected"), [
    (" ls1 ", "LS1"), ("lS1 1a", "LS11A"), ("SW1A 1", "SW1A1"),
    (" sw1a 1aa ", "SW1A1AA"), ("LS10", "LS10"), ("GIR 0A", "GIR0A"),
    ("GIR 0AA", "GIR0AA"),
])
def test_literal_postcode_prefix_normalization(value, expected):
    """Case and spacing should not change the literal prefix a user requested."""
    assert homes.search_postcode(value) == expected


@pytest.mark.parametrize("value", ["", "LS", "L", "LS%", "LS1_", "LS1' OR 1=1--", "LS1AA", "123"])
def test_invalid_or_broad_search_never_connects(value, monkeypatch):
    """Reject area-only keys and SQL wildcards before any expensive database work."""
    connection = MagicMock()
    monkeypatch.setattr(homes, "connect_dashboard", connection)
    assert homes.search_postcode(value) == ""
    assert homes.search_homes(value, "ALL") == []
    connection.assert_not_called()


def test_search_binds_cursor_and_preserves_postcode_and_unit_identities(monkeypatch):
    """Keep flats/postcodes distinct and fetch one extra row to signal a next page."""
    rows = [
        {"postcode": "LS101AA", "house": "1", "unit": "FLAT 1", "street": "A STREET"},
        {"postcode": "LS101AA", "house": "1", "unit": "FLAT 2", "street": "A STREET"},
        {"postcode": "LS102AA", "house": "1", "unit": "FLAT 1", "street": "A STREET"},
    ]
    connection = MagicMock()
    connection.__enter__.return_value = connection
    cursor = connection.cursor.return_value.__enter__.return_value
    cursor.fetchall.return_value = rows
    monkeypatch.setattr(homes, "connect_dashboard", lambda: connection)
    after = ("LS101AA", "1", "", "A STREET")
    assert homes.search_homes(" ls1 ", "ALL", after=after, limit=2) == rows
    statement, parameters = cursor.execute.call_args.args
    assert statement == "SELECT * FROM analytics.search_homes(%s, %s, %s, %s, %s, %s, %s, %s)"
    assert parameters == ("LS1", "ALL", *after, 3, False)
    assert len({tuple(row.values()) for row in rows}) == 3
    assert cursor.execute.call_args_list[0].args[0] == "SET TRANSACTION READ ONLY"


@pytest.mark.parametrize("after", [
    ("LS101AA", "1", "", "STREET"), ("LS11AA", "1", ""),
    ("LS11AA", 1, "", "STREET"), ("SW1A1AA", "1", "", "STREET"),
])
def test_cursor_must_match_exact_district_and_complete_identity(after, monkeypatch):
    """A cursor from another search must not skip homes in the current scope."""
    connection = MagicMock()
    monkeypatch.setattr(homes, "connect_dashboard", connection)
    with pytest.raises(ValueError, match="cursor"):
        homes.search_homes("LS1", "ALL", after=after, exact_district=True)
    connection.assert_not_called()


@pytest.mark.parametrize("limit", [0, 101, True, "50"])
def test_page_size_is_bounded_before_database_call(limit, monkeypatch):
    """Bound work per request, including Python's bool-as-int edge case."""
    connection = MagicMock()
    monkeypatch.setattr(homes, "connect_dashboard", connection)
    with pytest.raises(ValueError, match="page size"):
        homes.search_homes("LS1", "ALL", limit=limit)
    connection.assert_not_called()


@pytest.mark.skipif(os.getenv("CAPSTONE_TEST_DB") != "1", reason="requires the local address-search function")
def test_live_prefix_pages_are_ordered_distinct_and_keep_actual_postcodes():
    """Confirm index-based pages include LS10 for LS1 and never repeat an address."""
    def identity(row):
        """Use the same full address key as the SQL ordering and next-page cursor."""
        return tuple(row[column] for column in ("postcode", "house", "unit", "street"))

    timings = []
    started = perf_counter()
    first = homes.search_homes("LS1", "ALL", limit=50)
    timings.append(perf_counter() - started)
    assert len(first) == 51
    first_ids = [identity(row) for row in first[:50]]
    assert first_ids == sorted(set(first_ids))
    assert all(homes.full_postcode(row["postcode"]) and row["postcode"].startswith("LS1")
               and row["house"] for row in first)
    assert any(row["postcode"].startswith("LS10") for row in first)
    started = perf_counter()
    second = homes.search_homes("LS1", "ALL", after=first_ids[-1], limit=50)
    timings.append(perf_counter() - started)
    second_ids = [identity(row) for row in second[:50]]
    assert first_ids[-1] < second_ids[0]
    assert not set(first_ids) & set(second_ids)
    assert second_ids == sorted(set(second_ids))
    exact = homes.search_homes("LS1", "ALL", limit=10, exact_district=True)
    assert exact and all(row["postcode"][:-3] == "LS1" for row in exact)
    narrower = homes.search_homes("LS11A", "ALL", limit=5)
    assert narrower and all(row["postcode"].startswith("LS11A") for row in narrower)
    print(f"LS1 first/next page seconds: {timings[0]:.3f}/{timings[1]:.3f}")
