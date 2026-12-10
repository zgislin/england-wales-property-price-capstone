# Data profiling report

Profiled on 1 December 2026 from the three snapshots downloaded that day. The profiler verified the three file sizes and SHA-256 checksums against the [acquisition manifest](../data/raw/manifest.json) before reading them. It streamed the UK CSV directly from the verified ZIP. A separate read-only check verified the extracted CSV and PDF against the same manifest. The sandbox blocked direct access to the extracted paths, while reading the ZIP worked within the sandbox.

| Dataset | Rows | Columns | Duplicate full rows beyond the first |
| --- | ---: | ---: | ---: |
| Price Paid Data 2025 | 1,004,363 | 16 | 0 |
| CPIH L522 | 667, including 8 metadata pairs and 659 observations | 2 | 0 |
| ONSPD May 2026, UK CSV | 2,726,477 | 53 | 0 |

The postcode row count excludes its header and the property file has no header. The [data dictionary](data_dictionary.md) gives measured blanks, distinct counts, field meanings and proposed types for every column. The [quality report](data_quality_report.md) distinguishes source characteristics from potential quality issues.

## Price Paid Data

- All **1,004,363** transaction IDs parsed as UUIDs and were unique. Dates ranged from **1 January to 31 December 2025**, with **364** distinct transfer dates, no invalid dates and no rows outside 2025. A calendar day without a record can occur in transaction data.
- All prices parsed as integers. There were **33,092** distinct prices, ranging from **£1 to £793,020,000**, with **0** zero and **0** negative prices. There were **36,620** sales at or above £1 million, **946** at or above £10 million, and **12** at or above £100 million. These nested thresholds are descriptive flags. A targeted cross-check found all 12 in category B, with 10 coded O and 2 coded T.
- The mean was **£394,167.96** and the median was **£285,000**. The gap shows the effect of the high-price tail on the average. Percentiles use the nearest-rank method, which takes the observed price at the rounded-up rank in the sorted sample.
- **2,590** postcodes were blank. All other values already used uppercase and one separating space and passed the profiler's broad shape check. There were **561,746** distinct nonblank postcodes before and after normalization. A valid-looking format does not establish directory membership.

| Percentile | 1st | 5th | 25th | 50th | 75th | 95th | 99th |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Price | £45,000 | £92,000 | £187,500 | £285,000 | £430,000 | £870,000 | £1,890,000 |

| Field | Observed codes and counts |
| --- | --- |
| Property type | D detached 233,922, S semi-detached 277,137, T terraced 273,697, F flat or maisonette 166,607, O other 53,000 |
| New build | N established 930,153, Y newly built 74,210 |
| Tenure | F freehold 782,359, L leasehold 222,004 |
| Category | A standard 831,521, B additional 172,842 |
| Record status | A 1,004,363, C 0, D 0 |

The publisher documents status as an instruction for the monthly change feed. The yearly file already incorporates publisher amendments. A valid UUID identifies a published record. It does not identify a physical property across sales or guarantee the same ID across reclassification. The counts describe one snapshot and can change with late registrations or corrections. [HM Land Registry field and update guidance](https://www.gov.uk/guidance/about-the-price-paid-data)

**Monthly transaction counts**  
2025-01 69,584, 2025-02 78,107, 2025-03 145,343, 2025-04 44,769, 2025-05 66,352, 2025-06 79,352, 2025-07 84,389, 2025-08 86,157, 2025-09 83,830, 2025-10 96,818, 2025-11 85,314, 2025-12 84,348.

## CPIH L522

| Row class | Count | Period coverage | Index range |
| --- | ---: | --- | --- |
| Metadata | 8 | Title, CDID, source dataset ID, PreUnit, unit, release date, next release and important notes | Applies to the series |
| Annual | 38 | 1988–2025 | 48.2–138.0 |
| Quarterly | 155 | 1988 Q1–2026 Q3 | 47.0–143.4 |
| Monthly | 466 | January 1988–October 2026 | 46.9–144.6 |

There were **382** monthly observations from January 1995 through October 2026, **0** missing months in that interval and **0** duplicate monthly or other observation labels. The only blank physical value cells were the `PreUnit` and `Important notes` metadata values. All 659 observations had finite, positive index values.

**March 2026 was 140.8**, consistent with the [project's source guidance](../guidance_docs/data-sources.md). The source basis is 2015 = 100. To express a sale in March 2026 pounds, multiply it by 140.8 and divide by the sale month's index. For the first published property row, the nominal £635,000 sale in May 2025 uses May's 138.0 index and gives **£647,884.06** in March 2026 pounds, rounded to the penny. This is a calculation check for the brief. [ONS published series](https://www.ons.gov.uk/economy/inflationandpriceindices/timeseries/l522/mm23)

The local release dated 18 November 2026 was compared with ONS version v134, dated 21 October 2026. All **465** shared monthly values were identical, and the newer version added October 2026 at **144.6**. This comparison covers two versions. Keeping release metadata and hashes makes later revision checks repeatable. [ONS previous versions](https://www.ons.gov.uk/economy/inflationandpriceindices/timeseries/l522/mm23/previous)

## ONS Postcode Directory

- **1,809,062** live postcodes (66.35%) had blank termination months. **917,415** were terminated (33.65%). Introduction months ranged from **August 1973 to April 2026**, termination months from **April 1976 to April 2026**, and **0** recorded terminations preceded introduction.
- All **2,726,477** normalized unit postcodes were nonblank and unique. All three representations agreed after normalization. `pcd7` and `pcd8` use padding, while `pcds` uses a single separator. **2,417** values fell outside the broad syntax heuristic, including terminated Welsh entries with an `NPT` outward code. The supplied directory remains the source of membership for the join.
- Eastings ranged from **54,899 to 655,593** metres and northings from **8,132 to 1,213,658** metres. Raw latitude ran **49.891969 to 99.999999**, and longitude **−8.163139 to 1.762773**. The **24,236** grid-quality-9 rows and **24,236** latitude sentinel rows represent unavailable grid locations under the guide. The latitude maximum is a sentinel. The deprivation rank field ranged from **0 to 32,844**, including zero, a documented pseudo value.
- The archive contains **45 CSVs in `Documents/`**. Use the included `CTRY`, `RGN`, and `LAD` lookup files to resolve current country, English region and local authority names. The country lookup also contains aggregate codes and blank trailing lines. The supplied `SSR` lookup describes a separate historical statistical region field. For the directory profile, use the UK-wide CSV as one input. The TXT and postcode-area splits are alternative representations that would overlap it if loaded together. Annex A of the included guide defines field codes and sentinel values. [ONS May 2026 release and user guide package](https://www.data.gov.uk/dataset/d416ce0f-8c63-4ab8-9a43-2908242391a3/ons-postcode-directory-may-2026)

| Country or dependency | Code | Rows | Region treatment |
| --- | --- | ---: | --- |
| England | E92000001 | 2,277,064 | Nine English regions and 7,061 blanks |
| Wales | W92000004 | 142,084 | W99999999 |
| Scotland | S92000003 | 230,924 | S99999999 |
| Northern Ireland | N92000002 | 63,240 | N99999999 |
| Channel Islands | L93000001 | 7,058 | L99999999 |
| Isle of Man | M83000003 | 6,107 | M99999999 |

| English region code | Name in supplied lookup | Rows |
| --- | --- | ---: |
| E12000001 | North East | 102,257 |
| E12000002 | North West | 306,913 |
| E12000003 | Yorkshire and The Humber | 221,933 |
| E12000004 | East Midlands | 175,685 |
| E12000005 | West Midlands | 204,229 |
| E12000006 | East of England | 253,256 |
| E12000007 | London | 332,637 |
| E12000008 | South East | 419,196 |
| E12000009 | South West | 253,897 |

For England and Wales analysis, use country codes E92000001 and W92000004. Use English region where present and report Wales as its own geography. The postcode directory records the latest known occurrence of a unit postcode. Reuse and boundary changes can affect historical interpretation. See the [relationship assessment](dataset_relationships.md).

## How to reproduce and interpret this work

Data profiling measures what is actually in a dataset before deciding how to store or clean it. For example, counting missing postcodes now shows why making a geography reference mandatory would reject some valid transactions. Checking lookup uniqueness now shows whether a join can multiply transactions and skew their totals.

Run `python -m src.profile` from the repository root, after following the [setup instructions](../README.md). The module streams CSVs in batches of 20,000 and updates counters, selected typed ranges and key sets. It holds key sets and price frequencies in memory for exact counts, and limits generic distinct-value tracking to 1,000 distinct items per field. For duplicate-key groups it checks full row equality. It calculates join counts from key multiplicities and emits aggregate JSON. A malformed CSV row width or a checksum mismatch ends the run with an error. No record was silently excluded or altered by profiling. Invalid numeric, date and index values, if present, are reported separately from valid ranges.

The checks describe these snapshots. Re-run them for each additional year and compare results before deciding which fields can be required, which source values need quality flags, and which geography version the final analysis should use.
