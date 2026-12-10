# Data Definition Language (DDL)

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
