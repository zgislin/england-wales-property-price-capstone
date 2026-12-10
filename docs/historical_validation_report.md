# Historical ingestion validation

The loader compares each year against the independently measured [historical source profile](historical_data_profile.md) and uses the approved [source selection](source_snapshot_policy.md). The final expected population is **31,258,759 transactions** across 31 completed reporting years. The original 2025 snapshot is verification-only.

## 1995 pilot

| Check | Observed |
| --- | ---: |
| Source / staging / fact rows | 797,173 / 797,173 / 797,173 |
| Postcodes matched | 796,632 (99.932135%) |
| Missing / unmatched nonblank postcodes | 537 / 4 |
| Monthly CPIH | 797,173 (100%) |
| Category A / B | 797,162 / 11 |
| Nominal price range | £1 to £5,610,000 |
| Registered fact source file ID | 4 |
| Transaction result | Committed |

The second pilot run found the committed snapshot and reconciled all 797,173 rows in **0.67 seconds** after preflight. A separate 2025 verification found the original **1,004,363 rows** and performed no writes.

## Restart observation

The original loader was stopped after 2002 committed so the remaining transactions could use local tuning. The interrupted 2003 attempt allocated source identity 12, which was absent from both the registry and facts afterward. The resumed 2003 load committed all **1,235,677** records once under source ID 13. PostgreSQL identity sequences can retain a gap after rollback. This preserves the distinction between a consumed identifier and a committed source snapshot.

## Automated checks

The complete suite passed **33 tests** with `CAPSTONE_TEST_DB=1`. One test exercised real PostgreSQL COPY and rollback against a session-local temporary table. The other 32 used local files or mocks. The live 1995 load, the interrupted 2003 restart and the committed-year reconciliations provide separate integration evidence against the project tables.

Category B observations before 2013 and equal non-ID payloads are retained. The archived files show the early Category B codes, but the available evidence does not establish how those entries received their labels. The 1,191 equal-payload groups across split files have distinct UUIDs and need separate business review. Neither observation is a basis for removing source rows.

## Final reconciliation

All **31,258,759** profiled records appear once at their source positions in staging and core. The independent read-only audit agreed with the source on all 31 annual counts, date and price ranges, and exact medians. The 37 selected property files appear in the registry with their approved checksums, along with the two existing lookup snapshots. The audit found zero repeated publisher UUID groups and zero duplicate source file and row-number positions.

| Check | Observed |
| --- | ---: |
| Facts after both left joins | 31,258,759 |
| CPIH matches | 31,258,759 (100%) |
| Postcode matches | 31,207,136 (99.834853%) |
| Missing postcodes | 50,246 |
| Unmatched nonblank postcodes | 1,377 |
| Category A / B | 29,460,625 / 1,798,134 |
| Sales at or above £100 million | 370, all Category B |
| Nominal price range | £1 to £900,000,000 |
| Postcode / CPIH / property type lookup rows | 2,726,477 / 466 / 5 |

The annual receipts preserve **1,883 Category B records dated before 2013**, in agreement with the source profile. This does not establish when they were classified. The 1,191 same-year groups with identical non-ID attributes remain in the facts. The team still needs to decide the analytical population and whether historical or contemporary boundaries should govern geography reporting.

The full replay verified all years in **98.93 seconds** and performed no inserts. There were no data-validation failures. The controlled 2003 interruption and recovery are documented above.

## Year-by-year execution

All recorded validations passed. For 2025, the duration is the final read-only replay duration, since the original 2025 rows were preserved.

| Year | Selected files | Source rows | Staging rows | Fact rows | Missing | Unmatched | CPIH match | Seconds | Outcome |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| 1995 | `pp-1995.csv` | 797,173 | 797,173 | 797,173 | 537 | 4 | 100.00% | 146.70 | Committed |
| 1996 | `pp-1996.csv` | 965,449 | 965,449 | 965,449 | 594 | 8 | 100.00% | 225.36 | Committed |
| 1997 | `pp-1997.csv` | 1,094,697 | 1,094,697 | 1,094,697 | 695 | 15 | 100.00% | 205.76 | Committed |
| 1998 | `pp-1998.csv` | 1,050,720 | 1,050,720 | 1,050,720 | 666 | 9 | 100.00% | 213.07 | Committed |
| 1999 | `pp-1999.csv` | 1,195,106 | 1,195,106 | 1,195,106 | 689 | 17 | 100.00% | 293.11 | Committed |
| 2000 | `pp-2000.csv` | 1,129,609 | 1,129,609 | 1,129,609 | 812 | 24 | 100.00% | 283.67 | Committed |
| 2001 | `pp-2001.csv` | 1,246,078 | 1,246,078 | 1,246,078 | 981 | 35 | 100.00% | 234.45 | Committed |
| 2002 | `pp-2002.csv` | 1,352,001 | 1,352,001 | 1,352,001 | 1,112 | 78 | 100.00% | 473.04 | Committed |
| 2003 | `pp-2003.csv` | 1,235,677 | 1,235,677 | 1,235,677 | 1,095 | 40 | 100.00% | 383.99 | Committed |
| 2004 | `pp-2004.csv` | 1,232,216 | 1,232,216 | 1,232,216 | 870 | 44 | 100.00% | 332.53 | Committed |
| 2005 | `pp-2005.csv` | 1,061,853 | 1,061,853 | 1,061,853 | 709 | 30 | 100.00% | 317.94 | Committed |
| 2006 | `pp-2006.csv` | 1,326,385 | 1,326,385 | 1,326,385 | 749 | 27 | 100.00% | 382.31 | Committed |
| 2007 | `pp-2007.csv` | 1,272,521 | 1,272,521 | 1,272,521 | 689 | 31 | 100.00% | 391.34 | Committed |
| 2008 | `pp-2008.csv` | 649,728 | 649,728 | 649,728 | 508 | 79 | 100.00% | 211.86 | Committed |
| 2009 | `pp-2009.csv` | 625,383 | 625,383 | 625,383 | 302 | 67 | 100.00% | 201.81 | Committed |
| 2010 | `pp-2010.csv` | 663,361 | 663,361 | 663,361 | 305 | 57 | 100.00% | 222.09 | Committed |
| 2011 | `pp-2011.csv` | 661,272 | 661,272 | 661,272 | 253 | 37 | 100.00% | 214.05 | Committed |
| 2012 | `pp-2012.csv` | 668,988 | 668,988 | 668,988 | 198 | 40 | 100.00% | 228.61 | Committed |
| 2013 | `pp-2013-part1.csv`, `pp-2013-part2.csv` | 811,205 | 811,205 | 811,205 | 436 | 21 | 100.00% | 269.66 | Committed |
| 2014 | `pp-2014-part1.csv`, `pp-2014-part2.csv` | 985,228 | 985,228 | 985,228 | 943 | 41 | 100.00% | 334.71 | Committed |
| 2015 | `pp-2015-part1.csv`, `pp-2015-part2.csv` | 1,011,807 | 1,011,807 | 1,011,807 | 904 | 21 | 100.00% | 295.32 | Committed |
| 2016 | `pp-2016-part1.csv`, `pp-2016-part2.csv` | 1,046,907 | 1,046,907 | 1,046,907 | 3,294 | 25 | 100.00% | 205.13 | Committed |
| 2017 | `pp-2017-part1.csv`, `pp-2017-part2.csv` | 1,067,701 | 1,067,701 | 1,067,701 | 5,750 | 49 | 100.00% | 203.75 | Committed |
| 2018 | `pp-2018.csv` | 1,037,678 | 1,037,678 | 1,037,678 | 5,134 | 36 | 100.00% | 201.06 | Committed |
| 2019 | `pp-2019.csv` | 1,012,324 | 1,012,324 | 1,012,324 | 4,411 | 24 | 100.00% | 197.78 | Committed |
| 2020 | `pp-2020.csv` | 898,370 | 898,370 | 898,370 | 3,225 | 16 | 100.00% | 187.86 | Committed |
| 2021 | `pp-2021.csv` | 1,282,325 | 1,282,325 | 1,282,325 | 3,877 | 43 | 100.00% | 257.16 | Committed |
| 2022 | `pp-2022.csv` | 1,077,653 | 1,077,653 | 1,077,653 | 2,957 | 34 | 100.00% | 223.53 | Committed |
| 2023 | `pp-2023-part1.csv`, `pp-2023-part2.csv` | 862,007 | 862,007 | 862,007 | 2,226 | 63 | 100.00% | 177.35 | Committed |
| 2024 | `pp-2024.csv` | 932,974 | 932,974 | 932,974 | 2,735 | 133 | 100.00% | 197.55 | Committed |
| 2025 | `pp-2025.csv` | 1,004,363 | 1,004,363 | 1,004,363 | 2,590 | 229 | 100.00% | 2.99 | Original, verified |
