# Postcode analysis

This comparison uses Category A and May 2026 reference geography. Both endpoints must have **at least 30 sales** before a named group can be ranked. The recent window uses 2021–2025 so readers can compare a shorter complete-year period with the long run. This date choice is an analysis assumption for sponsor review.

## Coverage and declines

| Period | Level | Observed named keys | Ranked | Real declines among ranked | Present at both endpoints but below threshold | One endpoint only |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 1995–2025 | area | 105 | 105 | 0 | 0 | 0 |
| 2021–2025 | area | 106 | 105 | 104 | 0 | 1 |
| 1995–2025 | district | 2,311 | 2,127 | 0 | 139 | 45 |
| 2021–2025 | district | 2,285 | 2,160 | 1,980 | 115 | 10 |
| 1995–2025 | sector | 8,273 | 6,668 | 0 | 1,289 | 316 |
| 2021–2025 | sector | 8,214 | 7,026 | 6,127 | 1,095 | 93 |

No eligible area, district or sector recorded a real decline over 1995–2025. In the shorter 2021–2025 window, **104 of 105 areas**, **1,980 of 2,160 districts**, and **6,127 of 7,026 sectors** declined. Each count uses its own level's eligible groups as denominator. Areas and districts can contain sectors with very different sales mixes.

## Highest and lowest eligible changes

| Period | Level | Position | Key | Sales at start / end | Start real median | End real median | Real change | Growth |
| --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: |
| 1995–2025 | area | Highest | WC | 306 / 262 | £198,723.81 | £972,602.85 | £773,879.04 | 389.42% |
| 1995–2025 | area | Lowest | FY | 4,655 / 4,967 | £94,426.23 | £174,473.99 | £80,047.76 | 84.77% |
| 2021–2025 | area | Highest | BL | 6,484 / 5,159 | £225,846.09 | £228,077.75 | £2,231.66 | 0.99% |
| 2021–2025 | area | Lowest | EC | 672 / 404 | £1,086,925.73 | £729,848.81 | £-357,076.92 | -32.85% |
| 1995–2025 | district | Highest | W1U | 106 / 91 | £296,902.68 | £2,736,933.05 | £2,440,030.37 | 821.83% |
| 1995–2025 | district | Lowest | NG1 | 41 / 83 | £117,333.33 | £153,481.06 | £36,147.73 | 30.81% |
| 2021–2025 | district | Highest | W1U | 63 / 91 | £1,643,087.97 | £2,736,933.05 | £1,093,845.08 | 66.57% |
| 2021–2025 | district | Lowest | W1T | 86 / 39 | £1,945,681.43 | £961,623.19 | £-984,058.24 | -50.58% |
| 1995–2025 | sector | Highest | M14 4 | 96 / 33 | £23,733.34 | £203,976.88 | £180,243.55 | 759.45% |
| 1995–2025 | sector | Lowest | PR8 1 | 57 / 61 | £135,013.70 | £136,718.84 | £1,705.14 | 1.26% |
| 2021–2025 | sector | Highest | L21 8 | 39 / 82 | £99,478.26 | £242,005.60 | £142,527.34 | 143.27% |
| 2021–2025 | sector | Lowest | CB2 8 | 41 / 60 | £1,758,429.97 | £496,524.99 | £-1,261,904.98 | -71.76% |

Several extreme district and sector estimates use a few dozen sales at one endpoint. Passing the 30-sale threshold does not establish stable estimates or a like-for-like mix.

## Location example and unresolved groups

| Period | Cardiff postcode grouping | Sales at start / end | Real change | Growth | Ranking status |
| --- | --- | ---: | ---: | ---: | --- |
| 1995–2025 | CF | 11,832 / 14,013 | £139,138.14 | 146.69% | Eligible |
| 2021–2025 | CF | 17,613 / 14,013 | £-12,812.61 | -5.19% | Eligible |
| 1995–2025 | CF10 | 121 / 221 | £73,911.30 | 68.09% | Eligible |
| 2021–2025 | CF10 | 226 / 221 | £-39,589.27 | -17.83% | Eligible |
| 1995–2025 | CF10 1 | 8 / 19 | £60,796.50 | 71.87% | Below threshold |
| 2021–2025 | CF10 1 | 13 / 19 | £-75,567.72 | -34.20% | Below threshold |

The Category A unresolved group had 540 sales in 1995, 217 in 2021 and 223 in 2025. It appears in the output without a rank. Smaller groups can diverge from the wider postcode area. May 2026 postcode assignment is a common reference for comparison, with uncertainty where postcodes moved, were reused, or changed boundaries.

## How the SQL works

[Postcode SQL](../sql/dql/business_postcode.sql) reads the existing median at each appropriate geographical grain. It filters to a single category population and three complete years. The endpoint CTE puts the start and end counts and medians side by side. `CASE` excludes unresolved and under-supported keys from ranking. `RANK` keeps tied estimates at the same rank and leaves a gap afterward. The percentage uses the earlier median. Avoid averaging sector medians to obtain an area median or treating a missing endpoint as zero.

Before running the bounded comparisons, a read-only EXPLAIN ANALYZE of [one complete year's sector medians](../sql/dql/business_postcode_probe.sql) took **11.64 server seconds** and reported **6,497 temporary blocks written**. The detailed query then took **103.663 seconds** and exported **307 aggregate rows**, including extremes, the area results, unresolved groups and the Cardiff example. The detailed postcode analysis covers those endpoints. Serving other slices interactively would benefit from a narrowly scoped refreshable aggregate. [Compact postcode results](../data/historical/business_analysis/postcode.csv)
