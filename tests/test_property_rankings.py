"""Check exact ranking definitions with small fixtures and release-pinned reads.

Offline tests use temporary JSON files. The opt-in SQL test replaces only the
base-source boundary with synthetic rows in a read-only, forced-rollback
transaction; it never inserts fixtures into staging or the historical facts.
"""

import json
import os

import pytest
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from src import property_rankings as rankings
from src.dashboard_data import DashboardDataError
from src.database import connect, verify_target


def empty_lists():
    """Give every independent ranking its own list."""
    return {kind: [] for kind in rankings.KINDS}


def cache_payload(signature="release-one"):
    """Make a minimal valid compact cache without connecting to PostgreSQL."""
    payload = {
        "schema_version": rankings.SCHEMA_VERSION, "signature": signature,
        "built_at": "2026-12-12T12:00:00+00:00", "scope": rankings.SCOPE,
        "statistics": {p: dict.fromkeys(rankings.STATISTICS, 0) for p in ("A", "ALL")},
        "populations": {p: empty_lists() for p in ("A", "ALL")},
    }
    payload["payload_sha256"] = rankings.payload_hash(payload)
    return payload


def test_small_cache_loads_without_a_database_and_rejects_wrong_release(tmp_path, monkeypatch):
    """Runtime must read the compact file, never trigger the expensive builder."""
    path = tmp_path / "rankings.json"
    monkeypatch.setattr(rankings, "CACHE", path)
    monkeypatch.setattr(rankings, "connect", lambda: pytest.fail("Runtime opened an admin connection"))
    rankings.atomic_write_json(path, cache_payload())
    assert rankings.load_rankings("release-one", "A") == empty_lists()
    assert rankings.load_rankings("release-one", "ALL") == empty_lists()
    with pytest.raises(DashboardDataError, match="property_rankings --refresh"):
        rankings.load_rankings("another-release", "A")


@pytest.mark.parametrize("problem", ["missing", "json", "changed", "scope", "rows"])
def test_missing_malformed_or_edited_cache_has_actionable_error(problem, tmp_path, monkeypatch):
    """An old definition or edited payload must not silently masquerade as live."""
    path = tmp_path / "rankings.json"
    monkeypatch.setattr(rankings, "CACHE", path)
    payload = cache_payload()
    if problem == "json":
        path.write_text("{bad json", encoding="utf-8")
    elif problem != "missing":
        if problem == "changed":
            payload["built_at"] = "edited"
        elif problem == "scope":
            payload["scope"] = {"property_types": ["O"]}
            payload["payload_sha256"] = rankings.payload_hash(payload)
        else:
            payload["populations"]["A"][rankings.KINDS[0]] = [None]
            payload["payload_sha256"] = rankings.payload_hash(payload)
        path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(DashboardDataError, match="property_rankings --refresh"):
        rankings.load_rankings("release-one", "A")


def test_merge_uses_pounds_then_complete_identity_and_keeps_ten():
    """Local ten candidates per disjoint partition are sufficient for global ten."""
    kind = "largest_price_increases"
    result = empty_lists()
    partitions = []
    for area in ("SW", "LS"):
        part = empty_lists()
        part[kind] = [
            {"postcode": area + "11AA", "house": str(i), "unit": "FLAT 1", "street": "A STREET",
             "price_increase_gbp": 1000 - i, "price_increase_pct": i * 100}
            for i in range(10)
        ]
        partitions.append(part)
        rankings.merge_partition(result, part)
    expected = sorted(partitions[0][kind] + partitions[1][kind],
                      key=lambda row: rankings.ranking_key(kind, row))[:10]
    assert result[kind] == expected
    assert len(result[kind]) == 10
    assert result[kind][0]["postcode"] == "LS11AA"
    assert result[kind][0]["price_increase_pct"] == 0


def test_invalid_population_does_not_read_file(monkeypatch):
    """A programming error is distinct from an absent optional cache."""
    monkeypatch.setattr(rankings, "CACHE", None)
    with pytest.raises(ValueError, match="population"):
        rankings.load_rankings("release-one", "B")


def fixture_sales():
    """Include flats, repeated records, ambiguous dates and out-of-scope rows."""
    rows = []

    def sale(house, date, price, **changes):
        """Vary one synthetic record while keeping its source provenance explicit."""
        row = {
            "source_file_id": 1, "source_row_number": len(rows) + 1,
            "postcode": "LS11AA", "house": house, "unit": "", "street": "A STREET",
            "sale_date": date, "price_gbp": price, "property_type_code": "T", "ppd_category": "A",
        }
        row.update(changes)
        rows.append(row)

    sale(" 1 ", "1995-01-01", 100, street="a street")
    sale("1", "1995-01-01", 100)  # Repeated official row counts as another record.
    sale("1", "2025-12-31", 300)
    sale("2", "1995-01-01", 1000)
    sale("2", "2010-01-01", 1500)  # Highest recorded sale differs from last sale.
    sale("2", "2025-12-31", 1300)
    sale("3", "2000-01-01", 500, unit="flat 1", property_type_code="F")
    sale("3", "2025-01-01", 600, unit=" FLAT 1 ", property_type_code="F")
    sale("3", "2025-01-01", 700, unit="FLAT 2", property_type_code="F")
    sale("4", "2020-01-01", 100)
    sale("4", "2020-01-01", 200)  # Same-day-only home is not long-term growth.
    sale("5", "2000-01-01", 1000)
    sale("5", "2025-01-01", 900)  # A loss must not enter a positive-increase list.
    sale("6", "2000-01-01", 800)
    sale("6", "2025-01-01", 800)
    sale("7", "2000-01-01", 200)
    sale("7", "2000-01-01", 250)  # Conflicting earliest prices are ambiguous.
    sale("7", "2025-01-01", 1000)
    sale("8", "2000-01-01", 1, postcode="SW1A1AA", ppd_category="B")
    sale("8", "2025-01-01", 10000, postcode="SW1A1AA", ppd_category="B")
    valid_count = len(rows)
    sale("EXCLUDED", "2025-01-01", 999999, property_type_code="O")
    sale("EXCLUDED", "2025-01-01", 999999, postcode=None)
    sale("EXCLUDED", "2025-01-01", 999999, postcode="INVALID")
    sale("  ", "2025-01-01", 999999)
    sale(None, "2025-01-01", 999999)
    sale("EXCLUDED", "1994-12-31", 999999)
    sale("EXCLUDED", "2026-01-01", 999999)
    sale("EXCLUDED", None, 999999)
    sale("EXCLUDED", "2025-01-01", 0)
    return rows, valid_count


@pytest.mark.skipif(os.getenv("CAPSTONE_TEST_DB") != "1", reason="requires local PostgreSQL for the read-only SQL fixture")
def test_sql_fixture_counts_homes_flats_and_only_positive_unambiguous_pound_growth():
    """Run the real grouping/ranking SQL without touching project source records."""
    rows, valid_count = fixture_sales()
    _, statement = rankings.queries()
    start = statement.index("    -- BEGIN SOURCE QUERY")
    end = statement.index("    -- END SOURCE QUERY")
    source = """
        SELECT * FROM jsonb_to_recordset(%(fixture)s::jsonb) AS x(
            source_file_id bigint, source_row_number bigint, postcode text,
            house text, unit text, street text, sale_date date, price_gbp bigint,
            property_type_code text, ppd_category text
        )
    """
    statement = statement[:start] + source + statement[end:]
    with connect() as connection, connection.transaction(force_rollback=True):
        connection.execute("SET TRANSACTION READ ONLY")
        verify_target(connection)
        with connection.cursor(row_factory=dict_row) as cursor:
            cursor.execute(statement, {"fixture": Jsonb(rows)})
            populations = {row["population"]: row for row in cursor.fetchall()}
    all_rows, category_a = populations["ALL"], populations["A"]
    assert all_rows["statistics"] == {
        "eligible_sale_count": valid_count, "home_count": 9,
        "full_postcode_count": 2, "positive_increase_home_count": 4,
    }
    assert category_a["statistics"]["eligible_sale_count"] == valid_count - 2
    assert category_a["statistics"]["home_count"] == 8
    assert all_rows["busiest_full_postcodes"] == [
        {"postcode": "LS11AA", "sale_count": 18}, {"postcode": "SW1A1AA", "sale_count": 2},
    ]
    traded = category_a["most_traded_homes"]
    assert [(r["house"], r["sale_count"]) for r in traded[:3]] == [("1", 3), ("2", 3), ("7", 3)]
    flats = [r for r in traded if r["house"] == "3"]
    assert {r["unit"]: r["sale_count"] for r in flats} == {"FLAT 1": 2, "FLAT 2": 1}
    increases = category_a["largest_price_increases"]
    assert [r["house"] for r in increases] == ["2", "1", "3"]
    assert increases[0]["price_increase_gbp"] == 300
    assert increases[0]["price_increase_pct"] == 30
    assert increases[1]["price_increase_pct"] == 200  # Percentage is context, not the ranking key.
    assert increases[0]["first_sale_date"] == "1995-01-01"
    assert increases[0]["last_sale_date"] == "2025-12-31"
    expensive = category_a["most_expensive_homes"]
    assert expensive[0]["house"] == "2" and expensive[0]["price_gbp"] == 1500
    assert expensive[0]["sale_date"] == "2010-01-01"
    assert len({(r["postcode"], r["house"], r["unit"], r["street"]) for r in expensive}) == len(expensive)
    assert all_rows["largest_price_increases"][0]["house"] == "8"
    for partition in populations.values():
        for kind in rankings.KINDS:
            assert partition[kind] == sorted(partition[kind], key=lambda row: rankings.ranking_key(kind, row))
            assert len(partition[kind]) <= 10
