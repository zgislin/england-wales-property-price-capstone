# Data Definition Language (DDL)

`buyer_tools.sql` is an optional application API installed by `python -m src.buyer_tools` after the full release is registered. It adds bounded budget distributions, latest eligible comparable sales and selected-home reference details. It creates no new base facts or indexes; the installer pins a release marker and grants only the required functions to the dashboard reader. Exact postcode lengths keep district `LS1` separate from `LS10`–`LS19`.

Apply these scripts in order to a new, empty PostgreSQL development database on PostgreSQL 15 or later. Run the complete set as a single transaction.

| Order | Script | Purpose |
| --- | --- | --- |
| 1 | [01_create_schemas.sql](01_create_schemas.sql) | Creates staging, core and analytics. |
| 2 | [02_create_source_registry.sql](02_create_source_registry.sql) | Creates the file registry referenced by staging and core. |
| 3 | [03_create_staging_tables.sql](03_create_staging_tables.sql) | Creates the three source-shaped staging tables. |
| 4 | [04_create_dimension_tables.sql](04_create_dimension_tables.sql) | Creates geography, CPIH and property type dimensions. |
| 5 | [05_create_fact_tables.sql](05_create_fact_tables.sql) | Creates the transaction fact and its dimension references. |
| 6 | [06_create_indexes.sql](06_create_indexes.sql) | Adds secondary indexes for the initial access patterns. |

See the [database design](../../docs/database_design.md) for DBeaver setup and the disposable-server validation plan. See the [data model](../../docs/data_model.md) for column and key details.

Each table starts by choosing its **grain**: what one row means. Staging and facts use `(source_file_id, source_row_number)` because revised files may repeat a transaction UUID. Geography and inflation use a source snapshot plus a postcode or month, so joins attach at most one reference row without mixing releases. Primary and unique keys enforce these rules and create their own indexes. Secondary indexes support the date, postcode and reference lookups used by reports.

Raw staging values stay as text so the original file can be audited. Typed core records keep unresolved references as `NULL` with an explicit postcode status. Analytics uses left joins to preserve those sales in quality counts. A missing reference means “unknown”, so it must not silently become a zero price or a discarded sale.

The remaining DDL files belong to later, explicit maintenance commands:

| Script | Purpose and reason |
| --- | --- |
| [analytics_foundation.sql](analytics_foundation.sql) | Pins approved property snapshots and shared references, then attaches them to individual transactions. |
| [analytics_growth.sql](analytics_growth.sql) | Defines consecutive-year growth, complete endpoint comparisons and quality counts consistently. |
| [postcode_annual.sql](postcode_annual.sql) | Defines the postcode cache. Every hierarchy level calculates medians from individual sales; child medians cannot be added or averaged into a parent median. |
| [property_sales.sql](property_sales.sql) | Exposes full-postcode sales and distinct address pages through narrowly scoped functions. A 50-home page reads one extra row to detect a next page. |
| [market_map.sql](market_map.sql) | Exposes annual full-postcode rankings and quarterly region counts without direct fact-table access. |

The Python maintenance modules install or refresh these objects in the required order. Refreshing postcode data publishes its release marker in the same transaction as the cache, so the dashboard can reject mixed releases. The address and map functions use `SECURITY DEFINER` to read owner-controlled tables while granting the dashboard only execution rights. Their fixed `search_path`, qualified object names and removal of default public execution are part of that boundary.
