# Data dictionary

The [database data model](data_model.md) maps these source fields to staging and core. A database fact row is identified by the file and record position. Publisher transaction UUID uniqueness below refers to the measured 2025 snapshot.

The CSV reader sees text in every source field. The inferred formats below describe the observed values, and the suggested types are for future use. Blanks include whitespace-only values. Distinct counts exclude blanks. A count of &gt;1,000 means the profiler reached its generic cardinality limit. Dedicated key and price counts are exact. See the [profiling report](data_profiling_report.md) for coverage and validation.

## HM Land Registry Price Paid Data

The 2025 file is headerless. Names below are assigned in publisher column order. Transaction ID, price, transfer date, postcode, property type and category are the main analytical fields. Tenure and new-build status are available for later comparisons. Address elements are text so that names, ranges and leading zeros survive. The publisher can issue a new transaction ID when a sale is reclassified. [Official column definitions and change guidance](https://www.gov.uk/guidance/about-the-price-paid-data#explanations-of-column-headers-in-the-ppd-price-paid-data)

| Position and field | Inferred format | Recommended type | Business meaning | Blank rows | Distinct nonblank |
| --- | --- | --- | --- | ---: | ---: |
| 1. `transaction_id` | UUID text | UUID | Publisher identifier for a published sale. Candidate transaction primary key within this snapshot. | 0 (0.00000%) | 1,004,363 |
| 2. `price` | Integer text | BIGINT | Nominal sale price in pounds stated on the transfer deed. Input for the inflation calculation. | 0 (0.00000%) | 33,092 |
| 3. `transfer_date` | Date with midnight suffix | DATE | Completion date on the deed. Derive the first day of the sale month for the CPIH relationship. | 0 (0.00000%) | 364 |
| 4. `postcode` | Text | Text | Postcode recorded for the original transaction. Preserve the source spelling and derive a normalized lookup key separately. | 2,590 (0.25787%) | 561,746 |
| 5. `property_type` | Code | Text | D detached, S semi-detached, T terraced, F flat or maisonette, O other. | 0 (0.00000%) | 5 |
| 6. `old_new` | Code | Text | Y newly built, N established building. | 0 (0.00000%) | 2 |
| 7. `duration` | Code | Text | Tenure. F freehold, L leasehold in this file. | 0 (0.00000%) | 2 |
| 8. `paon` | Text | Text | Primary Addressable Object Name. Usually the building number or name. | 0 (0.00000%) | &gt;1000 |
| 9. `saon` | Text | Nullable text | Secondary Addressable Object Name. Usually the flat or unit within the building. | 883,134 (87.92976%) | &gt;1000 |
| 10. `street` | Text | Nullable text | Street name supplied for the transaction. | 16,695 (1.66225%) | &gt;1000 |
| 11. `locality` | Text | Nullable text | Locality supplied for the transaction. | 616,135 (61.34585%) | &gt;1000 |
| 12. `town_city` | Text | Text | Postal town or city supplied for the transaction. | 0 (0.00000%) | &gt;1000 |
| 13. `district` | Text | Text | District name supplied for the transaction. Use a geography code for stable lookup joins. | 0 (0.00000%) | 318 |
| 14. `county` | Text | Text | County name supplied for the transaction. Retain it as a source attribute. | 0 (0.00000%) | 113 |
| 15. `ppd_category` | Code | Text | A standard Price Paid entry. B additional Price Paid entry, which can include non-standard and other property transactions. | 0 (0.00000%) | 2 |
| 16. `record_status` | Code | Text | A addition, C change, D deletion in the monthly change feed. For a yearly snapshot the publisher applies changes before publication. | 0 (0.00000%) | 1 |

## ONS CPIH L522

The two physical columns contain eight metadata pairs followed by annual, quarterly and monthly observations. The first pair is the series title. The semantic field names below are assigned for profiling. [ONS L522 series and download](https://www.ons.gov.uk/economy/inflationandpriceindices/timeseries/l522/mm23)

| Physical field | Inferred format | Recommended type | Business meaning | Blank rows | Distinct nonblank |
| --- | --- | --- | --- | ---: | ---: |
| `label` | Metadata label or period text | Text in staging. Use DATE for monthly period. | Metadata key or observation period. | 0 (0%) | 667 |
| `value` | Metadata text or decimal index | Text in staging. Use NUMERIC for the index. | Metadata value or CPIH all-items index, with 2015 = 100. | 2 (0.29985%) | 424 |

Across the 659 observation rows, both the period and index are complete. There are 659 distinct period labels and 418 distinct index values. A monthly lookup can use `(series_id, month_start)` as its candidate key, or add release identity if preserving multiple snapshots. Transaction month can reference the monthly key. The value 140.8 for March 2026 is the capstone's comparison basis.

## ONS Postcode Directory, May 2026

Names are the published CSV header. Meanings follow Annex A of the May 2026 user guide included in the ZIP. Text geography codes preserve leading zeros, national equivalents and pseudo codes. A blank count measures the file representation. Values such as a blank `doterm`, `W99999999` in `rgn25cd`, and 99.999999 in `lat` each have publisher-defined meanings. [Official release and ZIP listing](https://www.data.gov.uk/dataset/d416ce0f-8c63-4ab8-9a43-2908242391a3/ons-postcode-directory-may-2026)

| Field | Inferred format → recommended type | Business meaning | Blank rows | Distinct nonblank |
| --- | --- | --- | ---: | ---: |
| `pcd7` | Text → text | Unit postcode, 7-character padded format. | 0 (0.00000%) | 2,726,477 |
| `pcd8` | Text → text | Unit postcode, 8-character padded format. | 0 (0.00000%) | 2,726,477 |
| `pcds` | Text → text | Variable-length unit postcode with one separating space. Preferred source for the normalized join key. | 0 (0.00000%) | 2,726,477 |
| `dointr` | YYYYMM → DATE | Most recent introduction month. | 0 (0.00000%) | 579 |
| `doterm` | YYYYMM → nullable DATE | Most recent termination month. Blank indicates a live postcode. | 1,809,062 (66.35163%) | 466 |
| `cty25cd` | Text → text | County code, including pseudo codes for areas without an applicable county. | 11,071 (0.40606%) | 27 |
| `ced25cd` | Text → text | County electoral division code. | 7,061 (0.25898%) | &gt;1000 |
| `lad25cd` | Text → text | Local authority district or equivalent code. Candidate link to the supplied LAD lookup. | 11,071 (0.40606%) | 363 |
| `wd25cd` | Text → text | Electoral ward or division code. | 11,071 (0.40606%) | &gt;1000 |
| `parncp25cd` | Text → text | Civil parish, non-civil-parish area, or Welsh community code. | 11,071 (0.40606%) | &gt;1000 |
| `usrtypind` | Indicator → SMALLINT | Postcode user type. 0 small user, 1 large user. | 0 (0.00000%) | 2 |
| `east1m` | Integer → nullable INTEGER | Grid easting in metres. Northern Ireland uses the Irish National Grid. | 24,236 (0.88891%) | &gt;1000 |
| `north1m` | Integer → nullable INTEGER | Grid northing in metres. Northern Ireland uses the Irish National Grid. | 24,236 (0.88891%) | &gt;1000 |
| `gridind` | Indicator → SMALLINT | Grid reference positional quality code. 9 indicates unavailable coordinates. | 0 (0.00000%) | 8 |
| `hlth19cd` | Text → text | Former strategic health authority or equivalent national health-area code. | 8,187 (0.30028%) | 36 |
| `nhser24cd` | Text → text | NHS England region code or a pseudo code. | 7,061 (0.25898%) | 12 |
| `ctry25cd` | Text → text | Country or Crown dependency code. Use for the England and Wales scope. | 0 (0.00000%) | 6 |
| `rgn25cd` | Text → text | English region code or a pseudo code for other countries and dependencies. | 7,061 (0.25898%) | 14 |
| `ssr95cd` | Text → text | Former Standard Statistical Region code. | 7,061 (0.25898%) | 10 |
| `pcon24cd` | Text → text | Westminster parliamentary constituency code. | 11,071 (0.40606%) | 652 |
| `eer20cd` | Text → text | Former European electoral region code. | 11,071 (0.40606%) | 14 |
| `educ23cd` | Text → text | Local Learning and Skills Council, Welsh education area, or Scottish Enterprise Region code. | 8,187 (0.30028%) | 60 |
| `ttwa15cd` | Text → text | 2011 Census Travel to Work Area code. | 11,071 (0.40606%) | 230 |
| `pco19cd` | Text → text | Primary care organisation or equivalent health-area code. | 11,071 (0.40606%) | 199 |
| `itl25cd` | Text → text | National Local Administrative Unit level 1 equivalent code. | 11,071 (0.40606%) | 364 |
| `wdstl05cd` | Text → text | England and Wales statistical ward code. | 7,718 (0.28308%) | &gt;1000 |
| `oa01cd` | Text → text | 2001 Census Output Area or national equivalent code. | 11,071 (0.40606%) | &gt;1000 |
| `wdcas03cd` | Text → text | 2001 Census Area Statistics ward code. | 11,071 (0.40606%) | &gt;1000 |
| `npark16cd` | Text → text | National park code or pseudo code. | 8,187 (0.30028%) | 21 |
| `lsoa01cd` | Text → text | 2001 Census lower layer super output area or national equivalent code. | 11,071 (0.40606%) | &gt;1000 |
| `msoa01cd` | Text → text | 2001 Census middle layer super output area or national equivalent code. | 11,071 (0.40606%) | &gt;1000 |
| `ruc01ind` | Text → text | 2001 Census rural-urban classification code. | 11,071 (0.40606%) | 17 |
| `oac01ind` | Text → text | 2001 Census Output Area Classification code. | 11,071 (0.40606%) | 53 |
| `oa11cd` | Text → text | 2011 Census Output Area or Northern Ireland Small Area code. | 11,071 (0.40606%) | &gt;1000 |
| `lsoa11cd` | Text → text | 2011 Census lower layer super output area or national equivalent code. | 11,071 (0.40606%) | &gt;1000 |
| `msoa11cd` | Text → text | 2011 Census middle layer super output area or national equivalent code. | 11,071 (0.40606%) | &gt;1000 |
| `wz11cd` | Text → text | 2011 Census workplace zone code. | 11,071 (0.40606%) | &gt;1000 |
| `sicbl26cd` | Text → text | Sub-ICB location or national equivalent health-area code. | 11,071 (0.40606%) | 154 |
| `bua24cd` | Text → text | Built-up area code. | 253,987 (9.31557%) | &gt;1000 |
| `ruc11ind` | Text → text | 2011 Census rural-urban classification code. | 71,427 (2.61975%) | 19 |
| `oac11ind` | Text → text | 2011 Census Output Area Classification code. | 11,071 (0.40606%) | 77 |
| `lat` | Decimal → nullable NUMERIC(9,6) | Latitude in decimal degrees to six places. 99.999999 denotes unavailable coordinates. | 0 (0.00000%) | &gt;1000 |
| `long` | Decimal → nullable NUMERIC(9,6) | Longitude in decimal degrees to six places. 0.000000 accompanies unavailable coordinates in the guide. | 0 (0.00000%) | &gt;1000 |
| `lep21cd1` | Text → text | Primary Local Enterprise Partnership code. | 11,071 (0.40606%) | 43 |
| `lep21cd2` | Text → text | Secondary Local Enterprise Partnership code where partnerships overlap. | 2,688,592 (98.61048%) | 4 |
| `pfa23cd` | Text → text | Police force area code. | 11,071 (0.40606%) | 47 |
| `imd20ind` | Rank → nullable INTEGER | Index of Multiple Deprivation rank for the relevant 2011 area. Zero is a pseudo value. | 0 (0.00000%) | &gt;1000 |
| `cal26cd` | Text → text | Cancer Alliance code or pseudo code. | 10,602 (0.38885%) | 25 |
| `icb26cd` | Text → text | Integrated Care Board code or pseudo code. | 7,061 (0.25898%) | 41 |
| `oa21cd` | Text → text | 2021 Census Output Area or equivalent code. | 11,071 (0.40606%) | &gt;1000 |
| `lsoa21cd` | Text → text | 2021 Census lower layer super output area or national equivalent code. | 11,071 (0.40606%) | &gt;1000 |
| `msoa21cd` | Text → text | 2021 Census middle layer super output area or national equivalent code. | 11,071 (0.40606%) | &gt;1000 |
| `ruc21ind` | Text → text | 2021 Census rural-urban classification for England and Wales, with national equivalents including Northern Ireland 2022. | 71,427 (2.61975%) | 13 |

For the capstone, use `pcds` for a display postcode and normalize it for matching. Derive postcode area, district and sector from its outward and inward parts. Use `ctry25cd` for country, `rgn25cd` for English region, and keep introduction and termination months and the directory release as context. The normalized key is unique within this release. Country and region lookups apply to their documented codes, with explicit treatment of pseudo codes. See the [relationship assessment](dataset_relationships.md).
