# Proposed property dashboard MVP

The dashboard should help the sponsors compare observed transaction prices in England and Wales, understand the effect of inflation, and see the evidence behind each number. Propose complete years 1995–2025, Category A as the initial comparison population, and a 30-sale warning at each endpoint. Keep the combined population available. Confirm these policy choices and geography treatment with the sponsors.

| Page | Questions and visuals | Data and serving approach |
| --- | --- | --- |
| National trends | KPI cards for sales, median nominal price, median real price and real YoY. Line chart for nominal and March 2026 medians, volume bars, and a year table with mean prices and denominators. Show endpoints in pounds and percentages. | National cache via [national SQL](../sql/dql/business_national.sql). The measured analysis query returned 62 rows in 0.005 seconds. |
| Region and property type | England versus Wales comparison cards, regional real median trend lines, ranked endpoint bars, and a table with both endpoint counts. Offer property type tabs and clearly label when a result uses the national type population or selected regional/type groups. | Validated [region](../sql/dql/business_region.sql), [country and type](../sql/dql/business_country_type.sql), and [regional type](../sql/dql/business_region_type.sql) aggregate exports. Use a small refreshable result set for interactive reads. |
| Local detail and coverage | Search by postcode area, then show a district or sector result when supported. Show both endpoint counts, real prices, pound and percent change, and a reason when a group is unranked. Present missing and unmatched postcode counts and CPIH coverage in a separate panel. | Use the bounded [postcode summary](../sql/dql/business_postcode.sql) and [quality results](../sql/dql/business_quality.sql). The compact district/sector export contains ranked extremes, unresolved rows and a Cardiff example. Arbitrary drill-down would need precomputed detail or a benchmarked filtered query. |

## User controls

- A year or complete-year endpoint pair, reporting population, and geographic level. Use a property-type filter only where the backing result includes that grain.
- A clear title naming the population, reference month and reporting period. Label unresolved groups as **Unknown geography**. Keep their counts visible and out of ranked bars.
- Display warnings for low counts, missing endpoints and provisional coverage. The current build has no 2026 rows. A future incomplete year needs a separately labeled partial-period view.
- Provide a table export with year, geography, population, counts and units so a reviewer can reproduce a number.

A regional choropleth could help readers locate high and low growth. It requires approved boundary shapes that match the May 2026 codes and reuse terms. Ranked bars and tables meet the initial comparison need with the available data. Postcode polygon maps and arbitrary filters are candidates for later work.

## Refresh and rollout

For the MVP, prioritize national trends and regional/country comparisons, then add the property-type view and the scoped local example. Keep the combined category switch and quality panel in the first version. Refresh the national cache after a selected snapshot or CPIH policy changes. Recompute the compact aggregate exports under the same pinned selection, then rerun validation before publishing. A dashboard should use those outputs for common views and reserve heavier SQL for explicit drill-down. Report the cache or export timestamp to users. Confirm visual latency in the implemented product rather than treating SQL timings as page-load timings.

The measured regional and country/type exports took approximately **353 and 276 seconds** to compute, and the bounded postcode export took **104 seconds**. They belong in a batch refresh. The selected 2025 regional/type slice took **2.31 seconds** and is a useful candidate for a filtered live drill-down if end-to-end testing confirms acceptable latency. [Business query timings](business_insights.md#validation-and-measured-performance)
