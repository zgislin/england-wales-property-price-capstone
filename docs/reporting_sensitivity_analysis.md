# Reporting population sensitivity

These are two valid views of the selected source records. Category A only is the proposed standard-residential comparison. Combined reporting includes both categories and retains the existing analytic policy.

| National measure | Category A | Combined A and B |
| --- | ---: | ---: |
| 2025 sales | 831,521 | 1,004,363 |
| 2025 nominal median | £299,999 | £285,000 |
| 2025 nominal mean | £373,075.16 | £394,167.96 |
| 2025 real median | £304,103.67 | £291,865.62 |
| 2025 real mean | £380,824.56 | £402,319.48 |
| Nominal median change, 1995–2025 | +445.9490% | +418.6533% |
| Real median change, 1995–2025 | +163.7387% | +153.1250% |

Combined reporting lowers the 2025 nominal median by **£14,999** and raises the nominal mean by **£21,092.80**. Long-term real growth is **10.61 percentage points lower**. The population choice changes the headline, even though both populations show a substantial increase since 1995.

Regional leaders and trailers are stable at the endpoints. London's long-run gain moves from **253.36% to 238.49%** and the North East's from **102.81% to 82.62%**. Wales overtakes the North West in the combined ranking. All four standard property types have lower 2025 real medians under the combined population. Terraced has the highest real percentage growth of the standard types in both populations, with **171.44%** under Category A and **154.42%** combined. [Regional comparisons](regional_analysis.md) · [Property type analysis](property_type_analysis.md)

## Quality and what-if checks

- The [quality SQL](../sql/dql/business_quality.sql) found **1,883 Category B transactions dated before 2013** and **1,798,134** across the complete period. The archive does not explain when the early labels were assigned. Keep them and disclose the change in mix.
- All **370** sales of at least £100 million over 1995–2025 are Category B. The [read-only 2025 illustration](../sql/dql/business_extremes.sql) excluded 12 extreme prices from the diagnostic aggregates only. The nominal mean moved from **£394,167.96** to **£391,744.90**. The **£285,000** median stayed the same. The reporting views still include all such prices.
- The [historical profile](historical_data_profile.md) found **1,191 groups** with identical non-ID fields across selected split parts, all within the same year, with distinct UUIDs. The largest split-year count was **282 in 2014**. A matched group may include distinct sales or more than two occurrences. The group count does not establish a transaction removal count, and the report does not estimate a deduplicated median.
- **50,246 missing** and **1,377 unmatched** postcodes remain in the selected population. National totals include them. Geographic outputs keep an unresolved group and suppress its rank. Low-volume groups stay visible and are excluded from endpoint ranks where either period has fewer than 30 observations.
- **2026 contributes zero observations** because no provisional snapshot is loaded. The analysis explicitly uses complete years only, so a later provisional snapshot would not silently revise these comparisons.

## How the SQL works

`JOIN` limits the quality checks to approved file IDs. `GROUP BY` creates one year-and-category row and `FILTER` conditionally counts quality issues without removing the group. The 2025 price-tail example runs both aggregates over one population and filters only the illustrative versions. Apply category selection before aggregation. A difference between the two populations is evidence of sensitivity. It does not establish which property types or events caused that difference.
