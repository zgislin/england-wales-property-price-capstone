# Historical Price Paid Data profile

This profile uses the selected official annual files for 1995–2025, May 2026 ONSPD and the existing L522 snapshot. It reports the contents of the files on disk. See the [selection policy](source_snapshot_policy.md) for the coverage decision and the [acquisition report](historical_data_acquisition.md) for timing and storage.

The profiler streams each file record by record. It keeps price frequencies for a year so the median is exact, averaging the two middle values when needed. It normalizes postcode case and whitespace before checking membership and uses the transfer month for CPIH. Rates use all selected records as the denominator. A missing postcode is blank or whitespace only. An unmatched postcode is nonblank and absent from the selected directory.

Invalid records include parseable rows with unexpected column width, dates, identifiers, prices, category or status codes, or a transfer year different from the selected year. A record with several issues is counted once in the invalid column. A postcode syntax anomaly is a separate advisory flag. Fields from parseable records still contribute to their applicable measurements. Malformed CSV syntax that prevents reading a record fails the run, and no raw record is altered or discarded.

Duplicate identifier counts use canonical UUID bytes. An excess row is an occurrence after the first in the same file. A separate comparison groups records by a 128-bit fingerprint of their 15 non-ID fields. A shared fingerprint across files flags identical recorded attributes, whether or not the UUID is the same. The fingerprint comparison can identify overlap for review without storing all records in memory. Equal source attributes alone do not establish a duplicate sale.

## Coverage and price results by year

The three-worker run verified and profiled **31,258,759 records** in **664.41 seconds**. This includes **30,254,396** records from 1995–2024 and **1,004,363** from the reused 2025 snapshot. Timings include file verification and the cross-file duplicate passes. The aggregate [local profile JSON](../data/historical/profile.json) records each file's checksum, row counts and diagnostics.

| Year | Files | Transactions | Transfer date range | Min price | Median price | Max price | Category A | Category B |
| --- | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: |
| 1995 | 1 | 797,173 | 1995-01-01 to 1995-12-31 | £1 | £54,950 | £5,610,000 | 797,162 | 11 |
| 1996 | 1 | 965,449 | 1996-01-01 to 1996-12-31 | £1 | £57,000 | £7,000,000 | 965,441 | 8 |
| 1997 | 1 | 1,094,697 | 1997-01-01 to 1997-12-31 | £1 | £60,000 | £6,107,000 | 1,094,684 | 13 |
| 1998 | 1 | 1,050,720 | 1998-01-01 to 1998-12-31 | £1 | £65,000 | £21,500,000 | 1,050,706 | 14 |
| 1999 | 1 | 1,195,106 | 1999-01-01 to 1999-12-31 | £100 | £72,950 | £32,477,000 | 1,195,090 | 16 |
| 2000 | 1 | 1,129,609 | 2000-01-01 to 2000-12-31 | £146 | £80,000 | £12,600,000 | 1,129,573 | 36 |
| 2001 | 1 | 1,246,078 | 2001-01-01 to 2001-12-31 | £1 | £90,000 | £24,750,000 | 1,246,047 | 31 |
| 2002 | 1 | 1,352,001 | 2002-01-01 to 2002-12-31 | £180 | £110,000 | £8,300,000 | 1,351,970 | 31 |
| 2003 | 1 | 1,235,677 | 2003-01-01 to 2003-12-31 | £200 | £130,000 | £9,250,000 | 1,235,635 | 42 |
| 2004 | 1 | 1,232,216 | 2004-01-01 to 2004-12-31 | £280 | £150,000 | £92,555,918 | 1,232,155 | 61 |
| 2005 | 1 | 1,061,853 | 2005-01-01 to 2005-12-31 | £192 | £157,500 | £15,193,950 | 1,061,755 | 98 |
| 2006 | 1 | 1,326,385 | 2006-01-01 to 2006-12-31 | £100 | £166,000 | £12,400,000 | 1,326,277 | 108 |
| 2007 | 1 | 1,272,521 | 2007-01-01 to 2007-12-31 | £200 | £175,000 | £17,000,000 | 1,272,361 | 160 |
| 2008 | 1 | 649,728 | 2008-01-01 to 2008-12-31 | £200 | £170,000 | £53,803,654 | 649,541 | 187 |
| 2009 | 1 | 625,383 | 2009-01-01 to 2009-12-31 | £275 | £168,700 | £13,800,000 | 625,218 | 165 |
| 2010 | 1 | 663,361 | 2010-01-01 to 2010-12-31 | £100 | £182,000 | £16,200,000 | 663,176 | 185 |
| 2011 | 1 | 661,272 | 2011-01-01 to 2011-12-31 | £100 | £176,000 | £73,206,100 | 660,989 | 283 |
| 2012 | 1 | 668,988 | 2012-01-01 to 2012-12-31 | £100 | £180,000 | £54,959,000 | 668,554 | 434 |
| 2013 | 2 | 811,205 | 2013-01-01 to 2013-12-31 | £100 | £184,995 | £94,390,560 | 791,674 | 19,531 |
| 2014 | 2 | 985,228 | 2014-01-01 to 2014-12-31 | £100 | £190,000 | £132,500,000 | 919,381 | 65,847 |
| 2015 | 2 | 1,011,807 | 2015-01-01 to 2015-12-31 | £100 | £205,000 | £225,000,000 | 918,972 | 92,835 |
| 2016 | 2 | 1,046,907 | 2016-01-01 to 2016-12-31 | £1 | £215,000 | £370,000,000 | 922,835 | 124,072 |
| 2017 | 2 | 1,067,701 | 2017-01-01 to 2017-12-31 | £100 | £225,000 | £594,300,000 | 906,897 | 160,804 |
| 2018 | 1 | 1,037,678 | 2018-01-01 to 2018-12-31 | £100 | £230,000 | £569,200,000 | 875,575 | 162,103 |
| 2019 | 1 | 1,012,324 | 2019-01-01 to 2019-12-31 | £100 | £232,000 | £542,540,820 | 843,048 | 169,276 |
| 2020 | 1 | 898,370 | 2020-01-01 to 2020-12-31 | £1 | £249,995 | £400,000,000 | 753,695 | 144,675 |
| 2021 | 1 | 1,282,325 | 2021-01-01 to 2021-12-31 | £1 | £269,995 | £900,000,000 | 1,087,126 | 195,199 |
| 2022 | 1 | 1,077,653 | 2022-01-01 to 2022-12-31 | £1 | £280,000 | £480,000,000 | 910,157 | 167,496 |
| 2023 | 2 | 862,007 | 2023-01-01 to 2023-12-31 | £1 | £275,000 | £267,500,000 | 708,606 | 153,401 |
| 2024 | 1 | 932,974 | 2024-01-01 to 2024-12-31 | £1 | £280,000 | £180,000,000 | 764,804 | 168,170 |
| 2025 | 1 | 1,004,363 | 2025-01-01 to 2025-12-31 | £1 | £285,000 | £793,020,000 | 831,521 | 172,842 |

## Match coverage and quality by year

| Year | Missing postcode | Unmatched nonblank postcode | Postcode match | CPIH match | Nonstandard postcode | Invalid records | Within-file UUID excess |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1995 | 537 | 4 | 99.932135% | 100.000000% | 0 | 0 | 0 |
| 1996 | 594 | 8 | 99.937646% | 100.000000% | 0 | 0 | 0 |
| 1997 | 695 | 15 | 99.935142% | 100.000000% | 0 | 0 | 0 |
| 1998 | 666 | 9 | 99.935758% | 100.000000% | 0 | 0 | 0 |
| 1999 | 689 | 17 | 99.940926% | 100.000000% | 0 | 0 | 0 |
| 2000 | 812 | 24 | 99.925992% | 100.000000% | 0 | 0 | 0 |
| 2001 | 981 | 35 | 99.918464% | 100.000000% | 0 | 0 | 0 |
| 2002 | 1,112 | 78 | 99.911982% | 100.000000% | 0 | 0 | 0 |
| 2003 | 1,095 | 40 | 99.908148% | 100.000000% | 0 | 0 | 0 |
| 2004 | 870 | 44 | 99.925825% | 100.000000% | 0 | 0 | 0 |
| 2005 | 709 | 30 | 99.930405% | 100.000000% | 0 | 0 | 0 |
| 2006 | 749 | 27 | 99.941495% | 100.000000% | 0 | 0 | 0 |
| 2007 | 689 | 31 | 99.943419% | 100.000000% | 0 | 0 | 0 |
| 2008 | 508 | 79 | 99.909655% | 100.000000% | 0 | 0 | 0 |
| 2009 | 302 | 67 | 99.940996% | 100.000000% | 1 | 0 | 0 |
| 2010 | 305 | 57 | 99.945429% | 100.000000% | 0 | 0 | 0 |
| 2011 | 253 | 37 | 99.956145% | 100.000000% | 0 | 0 | 0 |
| 2012 | 198 | 40 | 99.964424% | 100.000000% | 0 | 0 | 0 |
| 2013 | 436 | 21 | 99.943664% | 100.000000% | 0 | 0 | 0 |
| 2014 | 943 | 41 | 99.900125% | 100.000000% | 0 | 0 | 0 |
| 2015 | 904 | 21 | 99.908579% | 100.000000% | 0 | 0 | 0 |
| 2016 | 3,294 | 25 | 99.682971% | 100.000000% | 0 | 0 | 0 |
| 2017 | 5,750 | 49 | 99.456870% | 100.000000% | 0 | 0 | 0 |
| 2018 | 5,134 | 36 | 99.501772% | 100.000000% | 0 | 0 | 0 |
| 2019 | 4,411 | 24 | 99.561899% | 100.000000% | 0 | 0 | 0 |
| 2020 | 3,225 | 16 | 99.639236% | 100.000000% | 0 | 0 | 0 |
| 2021 | 3,877 | 43 | 99.694305% | 100.000000% | 0 | 0 | 0 |
| 2022 | 2,957 | 34 | 99.722452% | 100.000000% | 0 | 0 | 0 |
| 2023 | 2,226 | 63 | 99.734457% | 100.000000% | 0 | 0 | 0 |
| 2024 | 2,735 | 133 | 99.692596% | 100.000000% | 0 | 0 | 0 |
| 2025 | 2,590 | 229 | 99.719325% | 100.000000% | 0 | 0 | 0 |

Across all years, **31,207,136** transactions matched a postcode (99.834853%). **50,246** were missing a postcode and **1,377** had a nonblank unmatched postcode. Match rates ranged from **99.456870% in 2017** to **99.964424% in 2012**. Coverage did not improve steadily with newer records. The 2017 low was driven primarily by **5,750 missing postcodes**. The only nonstandard-shaped postcode occurred in 2009. Every record matched monthly CPIH, every row had status A, and there were zero invalid or out-of-year rows under the stated checks.

The files contain **29,460,625 Category A** and **1,798,134 Category B** rows. The archived files contain **1,883 Category B** rows dated before 2013, despite publisher guidance that Category B transactions were identified from October 2013. Keep those records and treat Category B as a changing historical reporting population. The profile cannot determine why the earlier labels are present. The £1 minimum and £900,000,000 maximum are observed positive values. They remain in the profile. [HM Land Registry category definitions](https://www.gov.uk/guidance/about-the-price-paid-data#explanations-of-column-headers-in-the-ppd-price-paid-data)

## Duplicate and overlap checks

All **37 files** had zero duplicate UUIDs within a file, and **zero UUIDs** were shared across files. The non-ID fingerprint comparison found **17,597 excess rows within files** and **1,191 distinct payloads shared across files**. Every cross-file case was between the two selected parts for the same reporting year, with distinct UUIDs. No non-ID payload was shared between different reporting years.

| Split year | Equal non-ID payloads shared by both parts |
| --- | ---: |
| 2013 | 129 |
| 2014 | 282 |
| 2015 | 242 |
| 2016 | 172 |
| 2017 | 193 |
| 2023 | 173 |

These are candidate business overlaps. A coincident date, price and recorded address can represent more than one event. Route these findings to a future reconciliation audit and preserve both source records while the team investigates.

