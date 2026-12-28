"""Prepare official housing context once, then read a small release-pinned file.

ONS affordability, rent statistics and the UK House Price Index measure different
things. Keep their periods and definitions beside their values rather than
silently treating them as more sales from the capstone's own transaction data.
The dashboard never downloads files or uses an administrator connection here.
"""

import argparse
from datetime import UTC, datetime
from hashlib import sha256
import json
from math import isfinite
from pathlib import Path
import re

import pandas as pd
import requests

from .analysis import REPORT_DIR
from .dashboard_data import DashboardDataError, live_signature, load_release
from .database import ROOT
from .historical import write_json

CACHE = REPORT_DIR / "housing_context.json"
RAW = ROOT / ".local/housing_sources"
SCHEMA_VERSION = 1
LAST_SALES_YEAR = 2025
MAX_DOWNLOAD_BYTES = 32 * 1024**2
LOCAL_AUTHORITY = re.compile(r"(?:E0[6789][0-9]{6}|W060000[0-9]{2})")
SOURCES = {
    "affordability": {
        "name": "ONS house price to workplace-based earnings ratio",
        "filename": "earnings.xlsx",
        "publication_date": "2026-03-26",
        "page": "https://www.ons.gov.uk/peoplepopulationandcommunity/housing/datasets/ratioofhousepricetoworkplacebasedearningslowerquartileandmedian/current",
        "url": "https://www.ons.gov.uk/file?uri=%2Fpeoplepopulationandcommunity%2Fhousing%2Fdatasets%2Fratioofhousepricetoworkplacebasedearningslowerquartileandmedian%2Fcurrent%2Faff1ratioofhousepricetoworkplacebasedearnings.xlsx",
        "definition": "Median residential price for the year ending September divided by gross annual full-time individual earnings at the workplace, measured in April. Not household income.",
    },
    "rents": {
        "name": "ONS Price Index of Private Rents: monthly price statistics",
        "filename": "rents.xlsx",
        "publication_date": "2026-12-16",
        "page": "https://www.ons.gov.uk/economy/inflationandpriceindices/datasets/priceindexofprivaterentsukmonthlypricestatistics",
        "url": "https://www.ons.gov.uk/file?uri=%2Feconomy%2Finflationandpriceindices%2Fdatasets%2Fpriceindexofprivaterentsukmonthlypricestatistics%2F16december2026%2Fpriceindexofprivaterentsukmonthlypricestatistics.xlsx",
        "definition": "ONS local-area monthly private-rent benchmark, including new and existing tenancies. Not an individual home's rental valuation.",
    },
    "hpi": {
        "name": "HM Land Registry UK House Price Index",
        "filename": "indices.csv",
        "publication_date": "2026-12-16",
        "page": "https://www.gov.uk/government/statistical-data-sets/uk-house-price-index-data-downloads-october-2026",
        "url": "https://publicdata.landregistry.gov.uk/market-trend-data/house-price-index-data/Indices-2026-10.csv",
        "definition": "Mix-adjusted monthly house-price index. Annual figures here average all twelve monthly indices, rather than calculating a median sale price.",
    },
}
RENT_COLUMNS = {
    "Rental price": "monthly_rent_gbp",
    "Rental price one bed": "one_bed_gbp",
    "Rental price two bed": "two_bed_gbp",
    "Rental price three bed": "three_bed_gbp",
    "Rental price four or more bed": "four_or_more_bed_gbp",
    "Rental price detached": "detached_gbp",
    "Rental price semidetached": "semidetached_gbp",
    "Rental price terraced": "terraced_gbp",
    "Rental price flat maisonette": "flat_gbp",
}


def positive_number(value):
    """Leave suppressed or unreliable text cells missing instead of guessing.

    ONS uses markers such as [x] where a statistic is unavailable. Treating those
    cells as zero would falsely make an area appear cheap or unaffordable.
    """
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (ValueError, TypeError):
        return None
    return number if isfinite(number) and number > 0 else None


def year_from_column(column):
    """Read the same year from 'Year ending Sep 2025' and numeric 2025 headers."""
    match = re.fullmatch(r"(?:Year ending Sep )?((?:19|20)[0-9]{2})(?:\.0)?", str(column))
    return int(match[1]) if match else None


def affordability_values(frame, field):
    """Convert one explicitly labelled ONS sheet to area/year observations."""
    code_column = "Local authority code" if "Local authority code" in frame.columns else "Code"
    name_column = "Local authority name" if "Local authority name" in frame.columns else "Name"
    if code_column not in frame.columns or name_column not in frame.columns:
        raise ValueError("The ONS affordability table headers changed.")
    result = {}
    for record in frame.to_dict("records"):
        code = str(record[code_column]).strip()
        if not re.fullmatch(r"[EKW][0-9]{8}", code):
            continue
        for column, value in record.items():
            year = year_from_column(column)
            if year is not None and year <= LAST_SALES_YEAR:
                result[code, year] = {
                    "code": code, "name": str(record[name_column]).strip(),
                    "year": year, field: positive_number(value),
                }
    return result


def read_affordability(path):
    """Join price, earnings and published ratios by code/year, never by row order."""
    rows = {}
    with pd.ExcelFile(path, engine="openpyxl") as book:
        for prefix in ("1", "5"):
            for suffix, field in (("a", "median_price_gbp"), ("b", "median_earnings_gbp"),
                                  ("c", "price_to_earnings_ratio")):
                frame = pd.read_excel(book, sheet_name=prefix + suffix, header=1)
                for key, values in affordability_values(frame, field).items():
                    rows.setdefault(key, {}).update(values)
    records = sorted(rows.values(), key=lambda row: (row["code"], row["year"]))
    if not records or not any(row["year"] == LAST_SALES_YEAR for row in records):
        raise ValueError("The ONS affordability workbook has no 2025 observations.")
    return records


def read_rents(path):
    """Keep December snapshots and the latest month without relabelling averages.

    December provides a consistent dated local benchmark for each completed
    sales year. A separate latest snapshot retains newer context for readers who
    choose it; it is never substituted for an unavailable historical observation.
    """
    columns = ["Time period", "Area code", "Area name", *RENT_COLUMNS]
    frame = pd.read_excel(path, sheet_name="Table 1", header=2, usecols=columns, engine="openpyxl")
    frame["Time period"] = pd.to_datetime(frame["Time period"], errors="coerce")
    latest = frame["Time period"].max()
    if pd.isna(latest):
        raise ValueError("The ONS rents workbook has no dated observations.")
    selected = frame.loc[(frame["Time period"].dt.month == 12) | (frame["Time period"] == latest)]
    records = []
    for record in selected.to_dict("records"):
        code = str(record["Area code"]).strip()
        if not re.fullmatch(r"[EKW][0-9]{8}", code):
            continue
        period = record["Time period"].date()
        row = {"code": code, "name": str(record["Area name"]).strip(),
               "period": period.isoformat(), "year": period.year}
        for source, target in RENT_COLUMNS.items():
            row[target] = positive_number(record[source])
        records.append(row)
    if not records:
        raise ValueError("The ONS rents workbook has no usable geography rows.")
    return sorted(records, key=lambda row: (row["code"], row["period"]))


def read_hpi(path):
    """Average twelve monthly indices only when a calendar year is complete."""
    frame = pd.read_csv(path, usecols=["Date", "Region_Name", "Area_Code", "Index"])
    frame["Date"] = pd.to_datetime(frame["Date"], errors="raise")
    frame["Index"] = pd.to_numeric(frame["Index"], errors="coerce")
    frame = frame.loc[frame["Index"].gt(0) & frame["Index"].lt(float("inf"))
                      & frame["Date"].dt.year.ge(1995)].copy()
    if not frame["Date"].dt.day.eq(1).all():
        raise ValueError("The HPI source contains a date that is not a month start.")
    if frame.duplicated(["Area_Code", "Date"]).any():
        raise ValueError("The HPI source repeats an area and month.")
    frame["year"] = frame["Date"].dt.year
    records = []
    for (code, year), group in frame.groupby(["Area_Code", "year"], sort=True):
        if year <= LAST_SALES_YEAR and set(group["Date"].dt.month) == set(range(1, 13)):
            records.append({"code": code, "name": str(group["Region_Name"].iloc[0]),
                            "year": int(year), "annual_mean_index": float(group["Index"].mean()),
                            "month_count": 12})
    if not records:
        raise ValueError("The HPI source has no complete calendar years.")
    return records


def download_source(name):
    """Stream an allowlisted official URL with a byte cap and atomic replacement."""
    source = SOURCES[name]
    path = RAW / source["filename"]
    temporary = path.with_suffix(path.suffix + ".part")
    RAW.mkdir(parents=True, exist_ok=True)
    fingerprint = sha256()
    size = 0
    try:
        with requests.get(source["url"], stream=True, timeout=(15, 90)) as response:
            response.raise_for_status()
            with temporary.open("wb") as output:
                for chunk in response.iter_content(chunk_size=1024**2):
                    size += len(chunk)
                    if size > MAX_DOWNLOAD_BYTES:
                        raise ValueError("Official housing source exceeds the 32 MiB download limit.")
                    output.write(chunk)
                    fingerprint.update(chunk)
        if not size:
            raise ValueError("Official housing source is empty.")
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)
    return {**source, "sha256": fingerprint.hexdigest(), "size_bytes": size,
            "retrieved_at": datetime.now(UTC).isoformat(timespec="seconds")}


def payload_hash(payload):
    """Fingerprint parsed content as well as keeping the original download hashes."""
    contents = {key: value for key, value in payload.items() if key != "payload_sha256"}
    return sha256(json.dumps(contents, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def refresh():
    """Acquire external evidence explicitly and pin it to the current sales release."""
    signature = live_signature(load_release()[0])
    sources = {name: download_source(name) for name in SOURCES}
    payload = {
        "schema_version": SCHEMA_VERSION, "signature": signature,
        "built_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "sales_cutoff_year": LAST_SALES_YEAR, "sources": sources,
        "affordability": read_affordability(RAW / SOURCES["affordability"]["filename"]),
        "rents": read_rents(RAW / SOURCES["rents"]["filename"]),
        "hpi": read_hpi(RAW / SOURCES["hpi"]["filename"]),
    }
    if live_signature(load_release()[0]) != signature:
        raise RuntimeError("The sales release changed while housing context was prepared.")
    payload["payload_sha256"] = payload_hash(payload)
    write_json(CACHE, payload)
    return payload


def load_context(signature):
    """Read only local reviewed evidence; a page request never downloads sources."""
    message = "Official housing context is unavailable or belongs to another release. Run python -m src.housing_context --refresh."
    try:
        payload = json.loads(CACHE.read_bytes())
        if (payload["schema_version"] != SCHEMA_VERSION or payload["signature"] != signature
                or payload["sales_cutoff_year"] != LAST_SALES_YEAR
                or payload["payload_sha256"] != payload_hash(payload)):
            raise ValueError("The housing context release or fingerprint differs.")
        for name in ("affordability", "rents", "hpi"):
            if not isinstance(payload[name], list) or not payload[name]:
                raise ValueError("A housing context table is absent.")
        return payload
    except (OSError, KeyError, TypeError, ValueError) as error:
        raise DashboardDataError(message) from error


def local_authorities(signature):
    """Offer only named authorities that occur in the acquired official tables."""
    authorities = {}
    for row in load_context(signature)["affordability"]:
        if LOCAL_AUTHORITY.fullmatch(row["code"]):
            authorities[row["code"]] = row["name"]
    return sorted(({"code": code, "name": name} for code, name in authorities.items()),
                  key=lambda row: (row["name"], row["code"]))


def area_context(signature, code, year=LAST_SALES_YEAR):
    """Match exact geography codes and preserve missing years instead of filling them."""
    if not isinstance(code, str) or not re.fullmatch(r"[EKW][0-9]{8}", code):
        raise ValueError("Choose a valid official area code.")
    if isinstance(year, bool) or not isinstance(year, int) or not 1995 <= year <= 2100:
        raise ValueError("Choose a valid context year.")
    payload = load_context(signature)
    affordability = next((row for row in payload["affordability"]
                          if row["code"] == code and row["year"] == year), None)
    rents = [row for row in payload["rents"] if row["code"] == code and row["year"] == year]
    rent = max(rents, key=lambda row: row["period"]) if rents else None
    hpi = [row for row in payload["hpi"] if row["code"] == code and row["year"] <= min(year, LAST_SALES_YEAR)]
    return {"affordability": affordability, "rent": rent, "hpi": hpi,
            "sources": payload["sources"], "built_at": payload["built_at"]}


def hpi_series(signature, area_code="E92000001", start_year=1995, end_year=LAST_SALES_YEAR):
    """Return a named area's complete annual indices for a labelled benchmark chart."""
    return [row for row in load_context(signature)["hpi"]
            if row["code"] == area_code and start_year <= row["year"] <= end_year]


def main(argv=None):
    """Require an explicit maintenance command before downloading external data."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--refresh", action="store_true", required=True)
    parser.parse_args(argv)
    try:
        payload = refresh()
    except (DashboardDataError, OSError, ValueError, RuntimeError, requests.RequestException) as error:
        raise SystemExit(f"Could not prepare official housing context ({type(error).__name__}): {error}") from error
    print(f"Prepared {len(payload['affordability'])} affordability, {len(payload['rents'])} rent and {len(payload['hpi'])} annual HPI observations.")
    return 0


if __name__ == "__main__":
    main()
