# Property type analysis

Category A covers the four standard residential groupings in these comparisons. Other property types are visible under the combined population and may include nonstandard property records. Prices below describe the observed transactions.

| Property type | Sales 1995 / 2025 | 1995 nominal median | 2025 nominal median | 1995 real median | 2025 real median | Real change | 1995–2025 real growth |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Detached | 192,181 / 221,553 | £86,500.00 | £420,000.00 | £182,557.38 | £429,331.37 | £246,773.99 | 135.18% |
| Flat/maisonette | 110,920 / 135,111 | £46,000.00 | £245,000.00 | £97,249.25 | £249,203.54 | £151,954.29 | 156.25% |
| Semi-detached | 242,960 / 250,764 | £53,000.00 | £275,000.00 | £112,048.05 | £279,581.36 | £167,533.31 | 149.52% |
| Terraced | 251,101 / 224,093 | £42,750.00 | £240,000.00 | £90,229.51 | £244,914.88 | £154,685.37 | 171.44% |

Detached had the highest 2025 median, **£429,331.37 real**, and largest real pound increase, **£246,773.99**. Terraced had the strongest real percentage increase (**+171.44%**) from the lowest starting median. All four fell in real terms from 2021 to 2025. Flats/maisonettes fell most (**−16.85%**) and semi-detached fell least (**−10.52%**). Their nominal medians rose over the same period.

## Selected annual points

Real median followed by transaction count. The [country/type export](../data/historical/business_analysis/country_type.csv) contains all 31 Category A years and the combined-population endpoints.

| Year | Detached | Semi-detached | Terraced | Flats/maisonettes |
| --- | --- | --- | --- | --- |
| 1995 | £182,557.38 (192,181) | £112,048.05 (242,960) | £90,229.51 (251,101) | £97,249.25 (110,920) |
| 2007 | £460,404.28 (255,793) | £287,002.40 (343,822) | £245,090.04 (396,178) | £273,168.86 (276,568) |
| 2009 | £395,950.51 (149,110) | £254,193.57 (179,506) | £224,254.84 (179,666) | £239,184.60 (116,936) |
| 2021 | £491,014.49 (302,941) | £312,463.77 (311,149) | £278,718.86 (292,133) | £299,710.14 (180,903) |
| 2025 | £429,331.37 (221,553) | £279,581.36 (250,764) | £244,914.88 (224,093) | £249,203.54 (135,111) |

Detached sales rose from approximately **24.1%** of Category A volume in 1995 to **26.6%** in 2025. Terraced sales moved from **31.5%** to **27.0%**. A national median can move when the mix of sales changes. The data does not isolate how much of the change comes from sales mix, housing characteristics or price change within types.

## 2025 Category A regional comparison

| Region | Type | Sales | Real median |
| --- | --- | ---: | ---: |
| London | Detached | 4,217 | £930,867.05 |
| London | Flat/maisonette | 45,685 | £454,193.55 |
| London | Semi-detached | 13,463 | £641,410.73 |
| London | Terraced | 24,342 | £606,025.82 |
| North East | Detached | 9,933 | £310,360.03 |
| North East | Flat/maisonette | 3,396 | £108,626.01 |
| North East | Semi-detached | 13,850 | £178,500.19 |
| North East | Terraced | 12,298 | £132,158.84 |
| Wales | Detached | 12,882 | £336,695.65 |
| Wales | Flat/maisonette | 2,922 | £148,476.33 |
| Wales | Semi-detached | 12,778 | £218,728.32 |
| Wales | Terraced | 13,712 | £167,257.02 |

Even within one property type, region matters. The 2025 London flat/maisonette real median was **£454,193.55**, against **£108,626.01** in the North East and **£148,476.33** in Wales. This still compares different properties within each broad type. For example, the London sample contains far more flats than detached sales.

## Combined population and Other

Including Category B lowers the 2025 real median for all four standard types, and leaves their 2025 order unchanged. Terraced falls from **£244,914.88** to **£229,565.22**. The combined Other group has **53,000 sales** in 2025, a **£304,000 nominal median** and **£1,005,350.36 nominal mean**. It had only **nine** sales in 1995, so its long-run result fails the proposed support threshold. Keep Other separate when comparing residential types.

## How the SQL works

[Country and type SQL](../sql/dql/business_country_type.sql) reads the existing views at their proper grain. The union labels each level so country and type results cannot be confused. [Endpoint growth SQL](../sql/dql/business_country_type_growth.sql) joins the compact export to itself on population and group, pairing 1995 or 2021 with 2025. It subtracts medians and divides by the earlier value. Using the compact export avoids rereading the fact table. Run the parameterised query via `python -m src.analysis country_type_growth` after exporting `country_type`.

The [regional type query](../sql/dql/business_region_type.sql) filters one complete year, category and three locations before grouping. `PERCENTILE_CONT` takes the middle real price at each regional/type grain. `HAVING` applies the minimum count after grouping. Taking the average of regional or type medians would answer a different question. The country/type export took **276.285 seconds**. The regional/type slice took **2.311 seconds**, and the compact endpoint query took **0.023 seconds**.
