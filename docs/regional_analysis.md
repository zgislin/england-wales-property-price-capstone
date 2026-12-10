# Regional and country analysis

May 2026 ONSPD supplies a common geographic reference. A sale assigned to a current region may not have had the same postcode boundaries or allocation at the time. The annual [regional SQL export](../data/historical/business_analysis/region.csv) contains all 31 complete Category A years and combined Category A and B results at 1995, 2021 and 2025.

## Ranked long-term change and recent declines

| Rank | Region | Sales 1995 / 2025 | 1995 real median | 2025 real median | Real change | 1995–2025 growth | 2021–2025 growth |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | London | 108,758 / 87,707 | £153,638.27 | £542,898.13 | £389,259.86 | 253.36% | -15.71% |
| 2 | East of England | 93,157 / 96,059 | £121,397.59 | £357,879.45 | £236,481.86 | 194.80% | -12.88% |
| 3 | South East | 142,601 / 137,768 | £138,059.88 | £394,572.27 | £256,512.39 | 185.80% | -14.29% |
| 4 | South West | 83,233 / 91,184 | £116,480.00 | £319,538.88 | £203,058.88 | 174.33% | -12.36% |
| 5 | East Midlands | 64,613 / 75,179 | £96,524.59 | £258,488.12 | £161,963.53 | 167.80% | -10.30% |
| 6 | West Midlands | 71,769 / 76,866 | £104,296.30 | £262,422.94 | £158,126.64 | 151.61% | -9.31% |
| 7 | North West | 94,361 / 106,230 | £95,315.66 | £233,146.15 | £137,830.49 | 144.60% | -5.64% |
| 8 | Wales | 33,954 / 42,294 | £93,021.02 | £223,009.36 | £129,988.34 | 139.74% | -6.34% |
| 9 | Yorkshire and The Humber | 71,347 / 78,534 | £96,195.42 | £223,009.36 | £126,813.94 | 131.83% | -6.55% |
| 10 | North East | 32,829 / 39,477 | £89,580.84 | £181,677.42 | £92,096.58 | 102.81% | -7.98% |

**London** recorded the strongest long-term real median increase, **+253.36%**. The **North East** recorded the smallest, **+102.81%**. All nine English regions and Wales rose over 1995–2025. All ten declined over 2021–2025. London's real median fell most in that recent comparison (**−15.71%**), while the North West fell least (**−5.64%**).

The South East contributed **137,768** Category A sales in 2025, compared with **39,477** in the North East and **42,294** in Wales. Volume shows how many transactions inform the observed median. It also reflects coverage and what sold, so it cannot on its own establish market size or housing stock.

The ranking is sensitive near the middle. Including Category B keeps London first and the North East last. Wales moves from eighth to seventh and the North West moves from seventh to eighth. London's measured long-run growth falls to **238.49%** under the combined population. An unresolved region has no reported rank. A few historical source records map to a Scottish pseudo-region in contemporary ONSPD. This is an allocation warning, not a claim about a sale's historical jurisdiction.


## England versus Wales

Country medians were calculated directly from country transactions with the same Category A filter. England's country median is computed from its transactions across regions.

| Country | Sales 1995 / 2025 | 1995 real median | 2025 real median | Real change | 1995–2025 growth | 2021–2025 growth |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| England | 762,668 / 789,004 | £116,101.95 | £310,185.75 | £194,083.80 | 167.17% | -12.97% |
| Wales | 33,954 / 42,294 | £93,021.02 | £223,009.36 | £129,988.34 | 139.74% | -6.34% |

The country group with no resolved geography had **540 sales in 1995** and **223 in 2025**. These observations appear in national totals and have no geographic rank. The 2025 real median in England exceeded Wales by **£87,176.39**. In the combined population, England and Wales instead recorded **+156.12%** and **+130.34%** real growth over the long run. [Country endpoint SQL](../sql/dql/business_country_type_growth.sql)

## How the SQL works

[Regional SQL](../sql/dql/business_region.sql) reads medians computed directly at regional grain. The annual CTE applies the complete-year and population rules. Conditional aggregates place endpoint medians and counts on the same row. A join attaches those comparisons back to the region series and preserves the unresolved group using a null-safe key comparison. DENSE_RANK orders eligible percentages and gives equal growth equal rank without leaving gaps. A rank requires at least 30 sales at both long-run endpoints. Mixing populations or dividing by the later median would answer a different question.

The regional query took **353.481 seconds** for the complete Category A series plus the combined endpoints. Reuse the compact validated result for common report reads. One-off filtered comparisons can use the database view directly. [Analytical layer](analytical_layer.md)
