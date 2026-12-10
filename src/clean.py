"""Validate source values and resolve geography for the initial capstone load."""

import csv
import io
import re
from datetime import date
from decimal import Decimal
from uuid import UUID

from .profile import (
    MONTHS, POSTCODE_SHAPE, PROPERTY_CODES, PROPERTY_FIELDS, decimal,
    integer, month_span, postcode_key, transfer_date, year_month,
)

POSTCODE_FIELDS = (
    "pcd7 pcd8 pcds dointr doterm cty25cd ced25cd lad25cd wd25cd parncp25cd "
    "usrtypind east1m north1m gridind hlth19cd nhser24cd ctry25cd rgn25cd "
    "ssr95cd pcon24cd eer20cd educ23cd ttwa15cd pco19cd itl25cd wdstl05cd "
    "oa01cd wdcas03cd npark16cd lsoa01cd msoa01cd ruc01ind oac01ind oa11cd "
    "lsoa11cd msoa11cd wz11cd sicbl26cd bua24cd ruc11ind oac11ind lat long "
    "lep21cd1 lep21cd2 pfa23cd imd20ind cal26cd icb26cd oa21cd lsoa21cd msoa21cd ruc21ind"
).split()
CPIH_METADATA = {
    "Title", "CDID", "Source dataset ID", "PreUnit", "Unit",
    "Release date", "Next release", "Important notes",
}
COUNTRY_NAMES = {
    "E92000001": "England", "W92000004": "Wales", "S92000003": "Scotland",
    "N92000002": "Northern Ireland", "L93000001": "Channel Islands",
    "M83000003": "Isle of Man",
}
PSEUDO_REGIONS = dict(zip(
    ("W99999999", "S99999999", "N99999999", "L99999999", "M99999999"),
    ("W92000004", "S92000003", "N92000002", "L93000001", "M83000003"),
))


def property_values(row):
    """Validate a Price Paid record and return its typed ID, date, price and postcode key."""
    try:
        identifier, day, price = UUID(row[0]), transfer_date(row[2]), integer(row[1])
    except ValueError as error:
        raise ValueError("Invalid transaction identifier, transfer date or price") from error
    if not 0 < price <= 2**63 - 1:
        raise ValueError("Price must be a positive whole-pound value within BIGINT")
    for index, codes in PROPERTY_CODES.items():
        if row[index] not in codes:
            raise ValueError(f"Unexpected {PROPERTY_FIELDS[index]} code")
    return identifier, day, price, postcode_key(row[3]) or None


def monthly_cpih(rows):
    """Return exact monthly L522 values and release metadata, rejecting gaps or duplicates."""
    metadata, monthly = {}, {}
    for label, value in rows:
        if label in CPIH_METADATA:
            if label in metadata:
                raise ValueError(f"Duplicate CPIH metadata label {label}")
            metadata[label] = value
        elif re.fullmatch(r"[0-9]{4}(?: Q[1-4])?", label):
            continue
        else:
            year, separator, month = label.partition(" ")
            if not separator or not re.fullmatch(r"[0-9]{4}", year) or month not in MONTHS:
                raise ValueError("Unexpected CPIH period label")
            period = date(int(year), MONTHS[month], 1)
            index = decimal(value)
            if period in monthly or index <= 0:
                raise ValueError(f"Duplicate or nonpositive CPIH observation for {period}")
            monthly[period] = index
    if metadata.get("CDID") != "L522" or not metadata.get("Release date"):
        raise ValueError("Expected CPIH series L522 with a release date")
    if monthly.get(date(2026, 3, 1)) != Decimal("140.8"):
        raise ValueError("March 2026 CPIH must equal 140.8")
    expected = set(month_span(min(min(monthly), date(1995, 1, 1)), max(monthly)))
    if expected != {period.isoformat()[:7] for period in monthly}:
        raise ValueError("CPIH monthly coverage contains gaps")
    return monthly, metadata


def postcode_parts(key):
    """Return area, district and sector for a standard key, or nulls for legacy formats."""
    if not POSTCODE_SHAPE.fullmatch(key):
        return None, None, None
    district = key[:-3]
    area = re.match(r"[A-Z]+", district)[0]
    return area, district, f"{district} {key[-3]}"


def geography_lookups(archive):
    """Read official country, region and local authority name lookups from the verified ZIP."""
    maps = {}
    for code in ("CTRY", "RGN", "LAD"):
        members = [name for name in archive.namelist()
                   if name.startswith(f"Documents/{code} ") and name.endswith(".csv")]
        if len(members) != 1:
            raise ValueError(f"Expected one ONS {code} lookup CSV")
        lookup = {}
        with io.TextIOWrapper(archive.open(members[0]), encoding="utf-8-sig", newline="") as stream:
            reader = csv.reader(stream, strict=True)
            if next(reader)[:2] != [f"{code}25CD", f"{code}25NM"]:
                raise ValueError(f"Unexpected ONS {code} lookup header")
            for row in reader:
                if not row or not row[0].strip():
                    continue  # The official country lookup has empty padding rows.
                key, name = row[:2]
                if not name or key in lookup:
                    raise ValueError(f"Invalid or duplicate official {code} key")
                lookup[key] = name
        maps[code] = lookup
    return maps


class PostcodeCleaner:
    """Resolve names, normalized keys, dates and postal subdivisions for ONSPD rows."""

    def __init__(self, lookups):
        self.country = {**COUNTRY_NAMES, **lookups["CTRY"]}
        self.region = lookups["RGN"]
        self.authority = lookups["LAD"]

    def clean(self, row):
        """Return the typed geography and labels while retaining unresolved names as nulls."""
        pcd7, pcd8, pcds, start, end = row[:5]
        key = postcode_key(pcds)
        if not key or postcode_key(pcd7) != key or postcode_key(pcd8) != key:
            raise ValueError("ONS postcode representations disagree or are blank")
        introduced, terminated = year_month(start), year_month(end) if end else None
        if terminated and terminated < introduced:
            raise ValueError("Postcode termination precedes introduction")
        country_code, region_code, authority_code = row[16], row[17], row[7]
        country = self.country.get(country_code)
        if country_code not in COUNTRY_NAMES or not country:
            raise ValueError("Unrecognized ONS country code")
        region = (country if PSEUDO_REGIONS.get(region_code) == country_code
                  else self.region.get(region_code))
        return key, introduced, terminated, country, region, self.authority.get(authority_code), postcode_parts(key)
