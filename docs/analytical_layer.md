# PostgreSQL analytical layer

From the repository root, use the existing environment and local database configuration.

```powershell
python -m src.analytics
python -m src.analytics_audit
python -m src.analytics --cache-national
python -m pytest -q
```

On this Windows workspace, `.\.venv\tools\python.exe` can stand in for `python`. Deployment checks `property_capstone_dev` and creates reporting controls and views in one transaction. It verifies the approved source IDs against the source file checksums. The audit is read-only and records actual timings in `data/historical/analytics_audit.json`.

In DBeaver, connect to `property_capstone_dev`, refresh **Schemas → analytics → Views**, and double-click a view to see its columns. To run a single query, select it in the SQL editor and press **Ctrl+Enter**. Open [verify_analytics.sql](../sql/dql/verify_analytics.sql) and choose **Execute SQL Script** for the full set of read-only checks. A summary query can still read and sort many sales, so filter by reporting year and population when you only need a subset.

## Reporting controls

| Object | Grain and use |
| --- | --- |
| `approved_property_snapshot` | One approved property file ID with reporting year and part slot. Source IDs link to the SHA-256 and release in `core.source_file`. |
| `reference_release` | One policy row pinning the ONSPD file, L522 release and reference month. |
| `geography_name` | One readable name per ONSPD release, lookup type and code. Names are seeded from the supplied country and region CSVs, with Crown dependency names documented in Annex A of the publisher's user guide. |
| `vw_approved_property_sources` | One eligible file per selected slot. A year is eligible once it has exactly slot 0 (whole file) or both slots 1 and 2 (split files). It supplies the year status. |

## Views and functions

| View or function | Row grain and purpose |
| --- | --- |
| `vw_property_transactions` | One selected fact row per file ID and row number. Exposes UUID, file ID, path, checksum, property release, transfer date, sale year, year status, month, nominal and real prices, CPIH inputs, category, status, property type and name, both postcode forms, postcode subdivisions, region and country names and codes, postcode match status, and lookup release IDs. |
| `vw_annual_national` | One row per year and reporting population for the selected England and Wales sale population, including unresolved geography. |
| `vw_annual_region` | One row per year, population and May 2026 region code, including the Wales code and an unresolved group. |
| `vw_annual_country` | One row per year, population and country code, including unresolved geography. Use England and Wales codes for the country comparison. |
| `vw_annual_property_type` | One row per year, population and source property type code, with a human-readable name. |
| `vw_annual_postcode_area` | One row per year, population and derived area, for example SW. |
| `vw_annual_postcode_district` | One row per year, population and derived outward code, for example SW1A. |
| `vw_annual_postcode_sector` | One row per year, population and outward code plus the first inward digit, for example SW1A 1. |
| `vw_annual_prices` | The seven annual views combined with a `reporting_level` column. Filter to one level before comparing or summing. |
| `vw_annual_growth` | Annual view grain plus prior observation year, status, count and medians, and year-on-year nominal and real percentage growth. Growth and its warning flag are null across gaps or incomplete years. |
| `long_term_growth(start, end, level, population)` | One group present at both complete endpoints, returning endpoint counts, growth percentages, low-volume flag and rankings. Ranks skip positions after ties. Dense ranks do not skip. Unresolved and low-volume groups have no rank. |
| `vw_data_quality_annual` | One row per year and raw category. Diagnostic counts cover missing or unmatched postcodes, missing country or region names, legacy postcode shapes, and missing or invalid CPIH. |

All seven annual price views expose `sale_year`, `year_status`, `population`, `group_key`, `group_name`, `transaction_count`, `real_price_count`, `low_volume`, minimum and maximum nominal prices, and nominal and real means and medians. Unknown grouping keys remain null. Select a reporting population explicitly, since Category A rows are included in both `A` and `ALL`.

`analytics.mv_annual_national` is a materialised copy of the ordinary national summary, with the same columns and grain. Find it under **Materialized Views** in DBeaver. Use it for repeated national trend reads and use the ordinary view when you need the live selection. The cache is rebuilt explicitly with `--cache-national` after a policy or source change. The detailed geography and property type views continue to calculate their results on demand.

Geography and CPIH join on both parts of their foreign keys. The geography and the name joins are left joins, which keep unmatched facts visible. Postal subdivisions are derived only from matched standard-form keys, and legacy formats stay visible without a derived subdivision. The method, rounding and growth definitions are in the [inflation methodology](inflation_methodology.md). The [population policy](reporting_population.md) explains the eligibility rules.
