# Data Query Language (DQL)

Store `SELECT` queries that support your product and analysis here.

Use descriptive filenames and explain each query's purpose, expected inputs and results in SQL comments. Make clear how these queries are used by the application or to reproduce findings.

The `business_*.sql` files supply the reports run by `python -m src.analysis`. They return compact, reproducible results for the approved complete years. Category `A` is the main reporting population; `ALL` includes every category for sensitivity comparisons.

| Files | Result and reasoning |
| --- | --- |
| `business_national.sql`, `business_region.sql`, `business_country_type.sql` | Annual prices and comparison endpoints at their own geography/type grain. National and country medians come from transactions, not averages of smaller groups. |
| `business_country_type_growth.sql` | Binds the exported annual rows as JSON and compares matching population/group endpoints without rereading the fact table. |
| `business_postcode.sql`, `business_postcode_probe.sql` | Probe one year's sector coverage, then compare selected complete years. Rankings require both endpoints and at least 30 sales at each endpoint. |
| `business_region_type.sql` | Compares property mix within selected regions using one complete year and transaction-level real-price medians. |
| `business_quality.sql`, `business_extremes.sql` | Show unresolved records and the influence of extreme prices while keeping the official reporting population intact. |
| `business_check_national.sql`, `business_check_median.sql` | Independently compare cache endpoints and recalculate medians from the two middle rank positions. These checks can reveal an incorrect cache or aggregation definition. |
| `property_rankings.sql` | Maintenance query for the four full-history residential top-ten lists. It returns small candidate lists and supporting counts for Category A and Categories A and B combined; the dashboard reads the resulting JSON cache. |
| `verify_history.sql`, `verify_analytics.sql` | Read-only inspections of load coverage, source provenance, join cardinality and report outputs. |

Growth compares consecutive calendar years or explicitly named complete endpoints. Missing years and zero denominators leave growth unavailable rather than inventing a value. `IS NOT DISTINCT FROM` treats two `NULL` keys as the same unresolved group where reports need to retain it.

`property_rankings.sql` is run by `python -m src.property_rankings --refresh`, separately from the `business_*.sql` reports. Python binds its inclusive `lower` and exclusive `upper` full-postcode bounds for one postcode area at a time. Each home and full postcode belongs to one area, so an item outside its area's ten best cannot enter the global ten. Python can therefore merge the small candidate lists exactly without collecting every home's history in memory. Refresh is an administrator maintenance job; opening **Top 10 rankings** only reads `data/historical/business_analysis/property_rankings.json`, whose signature must match the validated release.

Read the query's common table expressions in order. `source_sales` joins the approved complete facts to their recorded addresses. `eligible` keeps 1995–2025 residential types D, S, T and F, positive prices, matched valid full postcodes and a house number or name, then separates the two populations. `home_totals` groups by full postcode, house, unit and street, after trimming and uppercasing the address. Its count includes repeated source records. `homes` finds endpoint prices and the date of the highest sale using fixed-size minimum and maximum aggregates. `increases` keeps positive nominal pound gains between different earliest and latest sale dates; conflicting prices on either endpoint date make the gain ambiguous and exclude that home from this list. `postcodes` adds the same eligible home-sale counts at full-postcode level.

Each list sorts by its ranking value descending, then by the recorded postcode and address. Explicit `COLLATE "C"` makes tied text values use a consistent order across database locale settings, and Python uses the same order when merging. Pound gain determines the increase ranking; its percentage is supporting context. This query supplies ordered positions rather than shared ranks for tied values. It also returns eligible-sale, home, full-postcode and positive-gain counts so the compact output can be reconciled. The [dashboard guide](../../docs/dashboard_user_guide.md) explains the interpretation and limits of these address-based results.

`src.history_audit` splits `verify_history.sql` at semicolons. Keep its comments free of semicolons and preserve statement order so each result still maps to the intended audit check. The verification scripts use read-only transactions; they inspect the loaded release without changing it.
