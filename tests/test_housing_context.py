"""Test official-file parsing and dated geography joins using small local evidence.

Synthetic workbooks contain the same labelled sheets as ONS releases. These
tests check the meanings of joins and missing values without needing a network
connection, a live database or a full-sized downloaded workbook.
"""

from copy import deepcopy
import json

import pandas as pd
import pytest

from src import housing_context as context
from src.dashboard_data import DashboardDataError


@pytest.mark.parametrize("value", [None, "[x]", "[u]", "32000 [u]", float("nan"), float("inf"), -1, 0, True])
def test_missing_or_unreliable_statistic_stays_missing(value):
    """A suppressed statistic must never become zero or an invented estimate."""
    assert context.positive_number(value) is None


def test_affordability_workbook_joins_codes_and_preserves_the_published_ratio(tmp_path):
    """A workbook's different row orders must not attach another area's earnings."""
    path = tmp_path / "earnings.xlsx"
    national = {"Code": ["E92000001"], "Name": ["England"]}
    local = {"Local authority code": ["E08000035", "E06000014"],
             "Local authority name": ["Leeds", "York"]}
    with pd.ExcelWriter(path, engine="openpyxl") as writer:
        for prefix, identity in (("1", national), ("5", local)):
            price = pd.DataFrame({**identity, "Year ending Sep 2025": [300000] * len(next(iter(identity.values())))})
            earnings = pd.DataFrame({**identity, 2025: pd.Series([40000] * len(price), dtype=object)})
            ratio = pd.DataFrame({**identity, 2025: pd.Series([7.51] * len(price), dtype=object)})
            if prefix == "5":
                earnings.loc[0, 2025] = "[x]"
                earnings.loc[1, 2025] = 50000
                earnings = earnings.iloc[::-1]
                ratio.loc[0, 2025] = "[x]"
            for suffix, frame in (("a", price), ("b", earnings), ("c", ratio)):
                frame.to_excel(writer, sheet_name=prefix + suffix, startrow=1, index=False)
    rows = {row["code"]: row for row in context.read_affordability(path)}
    assert rows["E08000035"]["median_price_gbp"] == 300000
    assert rows["E08000035"]["median_earnings_gbp"] is None
    assert rows["E08000035"]["price_to_earnings_ratio"] is None
    assert rows["E06000014"]["median_earnings_gbp"] == 50000
    assert rows["E92000001"]["price_to_earnings_ratio"] == 7.51


def test_rents_keep_dated_december_and_latest_snapshots_without_filling_history(tmp_path):
    """A 2026 rent observation must not silently replace December 2025 evidence."""
    rows = []
    for period, price in (("2025-11-01", 900), ("2025-12-01", 910), ("2026-11-01", 1000)):
        row = {"Time period": pd.Timestamp(period), "Area code": "E08000035", "Area name": "Leeds"}
        row.update({column: price for column in context.RENT_COLUMNS})
        rows.append(row)
    rows[-1]["Rental price one bed"] = "[x]"
    path = tmp_path / "rents.xlsx"
    with pd.ExcelWriter(path, engine="openpyxl") as writer:
        pd.DataFrame(rows).to_excel(writer, sheet_name="Table 1", startrow=2, index=False)
    parsed = context.read_rents(path)
    assert [row["period"] for row in parsed] == ["2025-12-01", "2026-11-01"]
    assert parsed[0]["monthly_rent_gbp"] == 910
    assert parsed[1]["one_bed_gbp"] is None


def test_hpi_averages_complete_years_and_rejects_duplicated_months(tmp_path):
    """An incomplete year cannot masquerade as a comparable annual index."""
    path = tmp_path / "indices.csv"
    rows = []
    for year, months in ((2024, range(1, 13)), (2025, range(1, 12))):
        for month in months:
            rows.append({"Date": f"{year}-{month:02}-01", "Region_Name": "England",
                         "Area_Code": "E92000001", "Index": month * 10})
    pd.DataFrame(rows).to_csv(path, index=False)
    assert context.read_hpi(path) == [{"code": "E92000001", "name": "England", "year": 2024,
                                       "annual_mean_index": 65, "month_count": 12}]
    pd.DataFrame(rows + [rows[0]]).to_csv(path, index=False)
    with pytest.raises(ValueError, match="repeats"):
        context.read_hpi(path)


def sample_payload():
    """Provide two dated observations so tests can catch unwanted carry-forward."""
    payload = {
        "schema_version": context.SCHEMA_VERSION, "signature": "sales-release",
        "sales_cutoff_year": 2025, "built_at": "2026-12-27T12:00:00+00:00", "sources": {},
        "affordability": [{"code": "E08000035", "name": "Leeds", "year": 2025,
                           "median_price_gbp": 250000, "median_earnings_gbp": 40000,
                           "price_to_earnings_ratio": 6.25}],
        "rents": [{"code": "E08000035", "name": "Leeds", "year": year,
                   "period": f"{year}-12-01", "monthly_rent_gbp": price}
                  for year, price in ((2025, 1000), (2026, 1100))],
        "hpi": [{"code": "E08000035", "name": "Leeds", "year": 2025,
                 "annual_mean_index": 110, "month_count": 12}],
    }
    payload["payload_sha256"] = context.payload_hash(payload)
    return payload


@pytest.fixture
def cached_context(tmp_path, monkeypatch):
    """Keep tests independent of the acquired local release and real source files."""
    path = tmp_path / "housing_context.json"
    payload = sample_payload()
    path.write_text(json.dumps(payload), encoding="utf-8")
    monkeypatch.setattr(context, "CACHE", path)

    def forbid_download(*args, **kwargs):
        """Interactive reads must never initiate an external network request."""
        pytest.fail("An interactive context read downloaded a source")

    monkeypatch.setattr(context.requests, "get", forbid_download)
    return path, payload


def test_runtime_joins_exact_codes_and_years_without_network(cached_context):
    """The selected period and authority must govern every contextual figure."""
    result = context.area_context("sales-release", "E08000035", 2025)
    assert result["affordability"]["price_to_earnings_ratio"] == 6.25
    assert result["rent"]["monthly_rent_gbp"] == 1000
    assert context.area_context("sales-release", "E08000035", 2024)["rent"] is None
    assert context.area_context("sales-release", "E06000014", 2025)["affordability"] is None
    assert context.local_authorities("sales-release") == [{"code": "E08000035", "name": "Leeds"}]
    assert context.hpi_series("sales-release", "E08000035", 2025, 2025)[0]["month_count"] == 12


@pytest.mark.parametrize("change", ["signature", "contents", "missing_table"])
def test_runtime_rejects_another_release_and_edited_or_missing_evidence(change, cached_context):
    """A plausible-looking number is insufficient without matching release evidence."""
    path, original = cached_context
    payload = deepcopy(original)
    if change == "signature":
        payload["signature"] = "another-release"
        payload["payload_sha256"] = context.payload_hash(payload)
    elif change == "contents":
        payload["affordability"][0]["median_price_gbp"] = 1
    else:
        payload["rents"] = []
        payload["payload_sha256"] = context.payload_hash(payload)
    path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(DashboardDataError, match="housing_context --refresh"):
        context.load_context("sales-release")


def test_invalid_geography_or_year_does_not_read_a_cache(monkeypatch):
    """Reject malformed selections before any file or connection work."""
    monkeypatch.setattr(context, "CACHE", None)
    with pytest.raises(ValueError, match="area code"):
        context.area_context("sales-release", "Leeds")
    with pytest.raises(ValueError, match="year"):
        context.area_context("sales-release", "E08000035", True)
