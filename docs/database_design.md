# PostgreSQL database design

The [profiling report](data_profiling_report.md) measured 1,004,363 distinct publisher transaction IDs in 2025, 2,726,477 unique normalized postcodes in May 2026, and a single CPIH record for each sale month. The [data model](data_model.md) describes the tables, constraints and relationships this design uses.

## Design decisions

| Decision | Reason |
| --- | --- |
| One fact row per source file and record number | Proves where each published row came from and supports repeatable imports. Publisher UUIDs can be compared across files without assuming global uniqueness or silently discarding duplicate candidates. |
| One postcode per ONSPD snapshot and one month per L522 snapshot | The lookup key identifies one row on each side of a versioned join. This preserves the observed many-to-one cardinality even if multiple releases are stored. |
| Optional geography match and CPIH observation | A missing lookup can be diagnosed while retaining the transaction. For geography, the fact records both what happened and which directory snapshot was consulted. |
| Property type as a five-code dimension | Gives a controlled set of readable labels for a core capstone comparison. Category, record status, tenure and new-build flags remain columns. There is no operational need for a separate table for each flag. |
| One file registry | A checksum and logical source key identify the exact version and distinguish replay from revision. Detailed attempt logs and data quality tables can wait for the loader's reconciliation requirements. |
| Exact monetary and index types | `BIGINT` preserves source pounds as integers. `NUMERIC` preserves the decimal index and permits decimal inflation calculations. |

## Business policies and constraints

- Preserve Category A and B entries and the source category and record-status fields. Category A is the proposed default for standard residential comparisons, subject to sponsor approval. The brief also asks for the overall market and property-type comparisons. A Category A-only product would narrow that scope, so views should disclose their population and support agreed Category B or all-record comparisons.
- Keep unusual prices. The 2025 range was £1 to £793.02 million, and all 12 sales at or above £100 million were Category B. Propose clearly labeled review flags for nonpositive values and high-price thresholds, with the cutoffs agreed before reporting. Store the source price and expose flags separately when analytics is implemented. A missing typed price or unrecognized typed field must be reconciled to its source text in staging.
- Keep the original and normalized postcode. Use `MATCHED`, `MISSING_POSTCODE` and `UNMATCHED_POSTCODE`. Postcode shape checks are diagnostic because the directory includes documented or legacy formats. A matched, terminated postcode remains eligible. A future loader validates statuses against the selected release. The SQL ensures that a `MATCHED` key exists, while unresolved statuses must carry the corresponding blank or nonblank normalized value.
- Use monthly L522 only in core. The 2015-based source value for March 2026 is **140.8**. Compute `price_gbp::NUMERIC * march_index / sale_month_index` with both index values drawn from the same approved CPIH snapshot. The reporting basis remains March 2026. If a new release changes that month's value, verify the revision and obtain agreement before adopting it. Test the published £635,000 May 2025 example against £647,884.06 when rounded to pennies. See the [source guidance](../guidance_docs/data-sources.md).
- Use the May 2026 postcode directory initially. Match the unit postcode, then use country codes `E92000001` and `W92000004` for England and Wales reporting. English region can be blank. Wales uses its country code for this comparison. The directory tracks the latest known postcode occurrence and contemporary boundaries, so the join cannot establish where every old sale belonged at the time.
- Investigate duplicate publisher UUIDs and changes, additions, or deletions across future loads. The 2025 file had only A statuses, and yearly files already reflect publisher corrections. Agree how revised or split annual files supersede one another and how to handle the monthly change feed before using it. Where identifiers change on reclassification, compare source releases and assess evidence before treating records as the same sale.

## Indexing strategy

PostgreSQL indexes created by primary and unique keys serve file-and-row lookups and exact dimension matches. Additional B-tree indexes support date ranges, postcode/date joins, monthly CPIH joins, and lookup by non-null publisher UUID. The geography dimension also has a release/country/region index. Type and category only have a few values, so there are no standalone fact indexes on them. Review plans and index maintenance costs with representative workloads before adding more indexes or partitioning. [PostgreSQL primary, unique and foreign key constraints](https://www.postgresql.org/docs/current/ddl-constraints.html)

## Create an empty development database in DBeaver

1. Create a PostgreSQL connection to your approved development server. Use the server, port and login details provided for your environment. Keep any password in DBeaver's approved credential storage.
2. With an approved connection to the maintenance database `postgres`, use **Auto-commit** and run `CREATE DATABASE property_capstone_dev;` as a role with `CREATEDB`, or ask the database administrator to provision it. PostgreSQL requires this command outside a transaction block. If the target database already exists, stop and confirm its purpose before making changes. [PostgreSQL CREATE DATABASE](https://www.postgresql.org/docs/current/sql-createdatabase.html)
3. Open a new connection whose **Database** is `property_capstone_dev`. Run `SELECT current_database(), current_user;` and confirm the intended development database and owner before running DDL.
4. In one SQL editor attached to that connection, paste the contents of the six scripts in the order in the [DDL guide](../sql/ddl/README.md). Set DBeaver script execution to **At script end** and **Stop + rollback**. Run the editor as one script with **SQL Editor → Execute SQL Script**. This applies the set in one transaction. [DBeaver SQL execution and script settings](https://dbeaver.com/docs/dbeaver/SQL-Execution/)
5. Refresh the database navigator. Check for three schemas, three staging tables, five core tables and an empty analytics namespace. Inspect table indexes and foreign keys. Use the scripts for a fresh database. For existing objects, review and write a migration before applying changes.

To inspect the schema, expand **Schemas → core → Tables** in Database Navigator and double-click `fact_transactions`. **Columns** shows each field and its type. **Constraints** shows the primary key and row rules. **Foreign Keys** shows which tables the fact references. Use the **Diagram** tab on the table or schema to view the relationships. [DBeaver diagrams](https://dbeaver.com/docs/dbeaver/ER-Diagrams/)

In the SQL editor, run a selected statement with **Ctrl+Enter**. These read-only checks identify the target, confirm table counts and check that the transaction fact is empty after setup and synthetic-test rollback.

```sql
SELECT current_database();

SELECT table_schema, COUNT(*) AS table_count
FROM information_schema.tables
WHERE table_schema IN ('staging', 'core', 'analytics')
  AND table_type = 'BASE TABLE'
GROUP BY table_schema
ORDER BY table_schema;

SELECT COUNT(*) AS transaction_count
FROM core.fact_transactions;
```

The expected results are `property_capstone_dev`, five core and three staging tables, and zero transactions. The grouped table query omits `analytics` while it is empty. Confirm that namespace separately in Database Navigator.

## Validation plan for a disposable database

Use a newly provisioned test database or an isolated local PostgreSQL instance matching the target version, with no existing project data. Apply the DDL, confirm object names in `information_schema` and index definitions in `pg_indexes`, and verify that all expected tables start empty. In a transaction, use synthetic rows to test the following, using savepoints or separate transactions for expected constraint failures.

- Stage the same record twice under one file and ordinal and expect a key violation. Stage it under a revised file and expect it to be accepted.
- Insert a matched, a missing-postcode and an unmatched-postcode transaction, including a Category B extreme price. Expect all three to persist within the test transaction. A false matched geography reference or an inconsistent missing status must fail.
- Check that the generated transaction month matches the transfer date. Try a mismatched month reference, a duplicate CPIH month, a nonpositive index and a non-finite index. Expect the invalid inserts to fail.
- Insert the same publisher UUID under two distinct source facts and expect acceptance. Check that release-scoped left joins return each source row once. Roll back synthetic data after the checks.

The six scripts ran successfully in `property_capstone_dev` on a local server reporting PostgreSQL 19.0. The verification found three schemas, eight tables, 41 primary, foreign, unique and check constraints, 26 required columns and 15 indexes. The synthetic checks passed and were rolled back. A second setup run verified the existing objects without replaying the DDL. All 18 Python tests passed. See the [DDL guide](../sql/ddl/README.md) for the script order.
