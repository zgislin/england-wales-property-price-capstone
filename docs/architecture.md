# Database architecture

The capstone uses one PostgreSQL database with three schemas. A **schema** is a named grouping inside a database. It lets us tell an incoming source table such as `staging.price_paid` from a typed table such as `core.fact_transactions`.

```mermaid
flowchart LR
    A["Verified local source files and manifest"] --> R["core.source_file<br/>Snapshot identity and provenance"]
    A --> S["staging<br/>Source-shaped text records"]
    R --> S
    S --> V["Validation and typed conversion"]
    V --> D["core<br/>Geography, CPIH and property type dimensions"]
    V --> F["core.fact_transactions<br/>One row per source record"]
    D --> F
    F --> P["Future release selection and analytical views"]
    D --> P
    P --> B["Future reporting and dashboard"]
```

| Layer | Responsibility | Example |
| --- | --- | --- |
| `staging` | Hold source records with their original field values and row order. A staged record has a file ID and record number so it can be traced to its source. | CPIH metadata, yearly, quarterly and monthly records remain together as published. |
| `core` | Store typed transactions, maintain lookup relationships and preserve file provenance. | Sale prices use whole-pound integers and March 2026 has an exact decimal CPIH value. |
| `analytics` | Reserve a namespace for future business views and reporting rules. | A view can select approved snapshots and calculate March 2026 pounds by region and property type. |

Staging gives the loader somewhere to land the source data before interpreting it. For example, a blank postcode can be audited exactly as received. Core then stores the source value, a nullable normalized key, and a match status. The 2025 [join assessment](dataset_relationships.md) shows why this matters. An inner postcode join would lose 2,819 transactions.

## Repeatable loading

The [initial ingestion command](data_ingestion.md) implements this flow for the three profiled snapshots. It uses one transaction-level advisory lock for the set and reconciles an exact replay without writing rows. Revised snapshot selection remains a future reporting decision.

1. Verify the file against the acquisition manifest. Register or resolve its `(dataset, source_key, sha256)` in `core.source_file`. For ONSPD this identifies the publisher ZIP, with row numbers from its national CSV member. Retain the member checksum in the local manifest.
2. Stream the source into staging by the file ID and 1-based logical record number. Count parsed records, allowing for the postcode header and keeping the CPIH metadata pairs. Concurrent load attempts wait on the same transaction-level advisory lock.
3. Validate source roles, row counts, known property type codes, postcode uniqueness and monthly CPIH coverage. Promote the dimensions before their dependent facts. Account explicitly for parse errors and keep original values in staging. Check property record counts against staged rows and check that a left join preserves the count.
4. Use the file and row keys to enforce lineage. A replay with the same snapshots leaves the same rows. Before supporting a revised file, define how to select a coherent set of property snapshots and lookup releases so revised or overlapping files cannot be counted together.

The registry is sufficient for initial, file-level provenance. Detailed load attempts and row-level issue logs can be added when the loader needs persisted reconciliation or multiple attempts need to be compared. Keep original files and their manifest according to the team's retention policy. The indexed core records can still point to the file registry if staging is pruned under a later retention policy.

## Scale and access

Use regular PostgreSQL tables and bulk loading for the first implementation. Start with the indexes in the [database design](database_design.md), refresh planner statistics after bulk loading, and check representative execution plans and table sizes before adding partitioning or summary tables. Stage only the national ONSPD CSV because the TXT and split files overlap it.

Use a database owner for schema setup, a restricted loader for future writes and read-only reporting access to approved analytics objects when those objects exist. Keep credentials in local connection settings or an approved secret store. The DDL creates namespaces and tables. Connection configuration and environment-specific role grants are separate.
