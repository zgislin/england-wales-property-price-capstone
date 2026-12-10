# Business insights on property prices in England and Wales

## Executive summary

The median Category A sale rose from **£54,950 to £299,999 nominally** between 1995 and 2025. After adjustment to March 2026 prices, it rose from **£115,304.92 to £304,103.67**, an increase of **£188,798.75 (+163.74%)**. Including Category B lowers the measured real growth to **153.13%**. The population choice matters to the headline.

Long-run gains coexist with recent declines. The Category A nominal median rose **3.09% in 2025** while the real median fell **1.54%**. All nine English regions and Wales had higher real medians over 1995–2025, and all ten had lower real medians over 2021–2025. London led long-run growth at **253.36%**, while the North East had the smallest increase at **102.81%**.

Postcode patterns depend on both the window and the geographic level. All 105 eligible areas recorded long-run real growth. Over 2021–2025, 104 declined. The Cardiff example shows a **−5.19%** change for area CF and **−17.83%** for district CF10. Sector CF10 1 lacked the 30 sales at each endpoint required for ranking.

## Evidence and interpretation

- [National analysis](national_analysis.md) shows every complete year's nominal and real median, mean, volume and annual growth. The largest volume drop was **622,820 Category A sales in 2008**. The data shows when the drop occurred. It does not establish why.
- [Regional and country analysis](regional_analysis.md) compares England, Wales and the English regions. Rankings include denominators. Including Category B swaps the long-term positions of Wales and the North West.
- [Property type analysis](property_type_analysis.md) compares the same categories separately. Sales of different types may enter or leave the market at different rates, changing the overall median even if a typical property of each type changes less.
- [Postcode analysis](postcode_analysis.md) shows how coverage and extremes change across areas, districts and sectors. It keeps low-volume and unresolved results visible without assigning them a rank.
- [Population sensitivity](reporting_sensitivity_analysis.md) documents early Category B labels, the extreme-price illustration, missing and unmatched postcodes, and the split-file groups with identical non-ID fields.

England's 2025 Category A real median was **£310,185.75**, based on 789,004 sales, versus **£223,009.36** in Wales, based on 42,294. Across the four standard property types, terraced recorded the strongest long-run real percentage growth (**171.44%**), while detached recorded the largest pound gain (**£246,773.99**). For 2021–2025, flats/maisonettes recorded the largest real decline among those types (**16.85%**).

These medians weight each registered sale equally and leave differences in size, condition and other property characteristics outside the calculation. Interpret them as changes in the prices of properties that sold. Establishing the causes would require separate evidence.

## Method and coverage

The analysis uses the 37 approved snapshots covering 1995–2025, with **31,258,759 selected transactions** and 100% monthly CPIH coverage. Prices use the pinned L522 March 2026 reference value of **140.8**. For example, a £635,000 sale in May 2025 is multiplied by 140.8 and divided by May's 138.0 index, giving **£647,884.06** in March 2026 pounds. Exact endpoint medians are independently checked using cumulative price frequencies. [Inflation methodology](inflation_methodology.md)

The 50,246 missing and 1,377 unmatched postcodes remain in the national population. Geographic comparisons use May 2026 ONSPD and may reflect postcode reuse, geographic boundary changes, or a mismatch between contemporary allocation and historic jurisdiction. The current selection has no 2026 property records. Queries filter explicitly to complete years. [Reporting population](reporting_population.md)

## Reproduce the analysis

From the repository root, run these commands with the existing environment and database configuration. In DBeaver, open the corresponding `business_*.sql` file from `sql/dql` on the same development database and execute it as a read-only query. Run the country/type growth query through the Python runner, which binds the preceding compact export as a parameter.

```powershell
python -m src.analysis national quality extremes
python -m src.analysis postcode_probe --explain
python -m src.analysis postcode check_national check_median
python -m src.analysis region country_type region_type country_type_growth
python -m src.business_validation
$env:CAPSTONE_TEST_DB = '1'
python -m pytest -q
```

The runner uses a read-only transaction and transaction-local 64 MB work memory. It writes compact CSV and JSON outputs under ignored `data/historical/business_analysis/`. Use `.\.venv\tools\python.exe` on this Windows workspace if needed. Run expensive reports separately on memory-constrained machines. The [traceability matrix](business_requirements_traceability.md) links requirements to the measured SQL.

The ten CSV exports total **92,173 bytes** and contain aggregate results. The execution plan is saved as a separate JSON file.

### Validation and measured performance

The analysis reconciled all national annual counts to the historical profile, and regional, country and type group totals to their corresponding national populations. All four cached year-and-population endpoints matched the ordinary national view for counts, means and medians. A separate query accumulated frequencies in price order, found the two middle positions and recomputed eight endpoint medians across both populations and price bases. All eight matched. Decimal checks independently verified the earlier-period growth denominators, and no ranked postcode group fell below 30 sales at either endpoint. The saved validation reported **zero discrepancies**. **45 automated tests passed**, including live PostgreSQL query planning.

| SQL script | Measured elapsed time |
| --- | ---: |
| [National annual series](../sql/dql/business_national.sql) | 0.005 s |
| [Regional series and ranks](../sql/dql/business_region.sql) | 353.481 s |
| [Country endpoints and property types](../sql/dql/business_country_type.sql) | 276.285 s |
| [Selected region/type medians](../sql/dql/business_region_type.sql) | 2.311 s |
| [Compact country/type growth](../sql/dql/business_country_type_growth.sql) | 0.023 s |
| [Postcode sector probe](../sql/dql/business_postcode_probe.sql) | 11.64 s server execution |
| [Postcode endpoints and ranks](../sql/dql/business_postcode.sql) | 103.663 s |
| [Coverage and category quality](../sql/dql/business_quality.sql) | 28.343 s |
| [Extreme-price illustration](../sql/dql/business_extremes.sql) | 1.051 s |
| [Cache-to-view endpoints](../sql/dql/business_check_national.sql) | 40.198 s |
| [Independent median method](../sql/dql/business_check_median.sql) | 21.158 s |

Before the detailed work, the PostgreSQL volume had approximately **112.95 GB** free and Windows reported **4.17 GB** available physical memory. These one-off timings reflect the local workload, including some concurrent read-only queries. They support the design choice to reuse saved aggregate results for interactive reads.

## Decisions and next steps for sponsors

Confirm whether Category A is the default and approve the proposed 30-sale rule, complete-year endpoints and common-geography treatment. Keep the combined comparison available and investigate early Category B labels and the identical-field groups without assuming they are duplicate transactions. Use [the dashboard proposal](dashboard_requirements.md) to agree on an MVP that surfaces the national and regional evidence before exposing more expensive postcode detail. Business findings and reusable SQL are ready for sponsor review.
