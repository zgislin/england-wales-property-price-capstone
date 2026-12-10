# PostgreSQL data model

**Grain** describes what one row represents. The transaction fact's grain is one property record in one source file. A **fact table** stores events and their measurements, such as sale prices. A **dimension table** describes the context of those events, such as geography and property type.

A **primary key** identifies one row. A **foreign key** checks that a referenced row exists. In a one-to-many relationship, many sales can reference the same postcode row, while each sale has at most one postcode match. **Constraints** reject invalid values or relationships. **Indexes** help PostgreSQL find rows without scanning the table, at the cost of storage and extra work during writes.

## Relationships

```mermaid
erDiagram
    SOURCE_FILE ||--o{ STAGING_PRICE_PAID : identifies
    SOURCE_FILE ||--o{ STAGING_CPIH : identifies
    SOURCE_FILE ||--o{ STAGING_POSTCODE_DIRECTORY : identifies
    SOURCE_FILE ||--o{ DIM_GEOGRAPHY : versions
    SOURCE_FILE ||--o{ DIM_INFLATION : versions
    SOURCE_FILE ||--o{ FACT_TRANSACTIONS : "identifies property source"
    SOURCE_FILE ||--o{ FACT_TRANSACTIONS : "identifies consulted geography release"
    DIM_GEOGRAPHY |o--o{ FACT_TRANSACTIONS : locates
    DIM_INFLATION |o--o{ FACT_TRANSACTIONS : adjusts
    DIM_PROPERTY_TYPE |o--o{ FACT_TRANSACTIONS : classifies
```

Each row linked directly to `core.source_file` references exactly one file in that role. Each fact has zero or one row in each dimension. A dimension row can support many facts. The fact and staging keys identify the same source record position. The fact points to the file registry, so staging retention can be managed independently.

## `core.source_file`

One row per distinct content snapshot of a logical source asset. This table provides provenance and a stable key for replay.

| Column | PostgreSQL type | Required | Meaning or constraint |
| --- | --- | --- | --- |
| `source_file_id` | BIGINT identity | Yes | Generated primary key. |
| `dataset` | TEXT | Yes | PRICE_PAID, CPIH_L522 or ONSPD. |
| `source_key` | TEXT | Yes | Nonblank logical asset key such as `price_paid/pp-2025.csv`. A split part has its own key. |
| `release_label` | TEXT | No | Publisher release date or label, where known. |
| `source_url` | TEXT | Yes | Nonblank official source URL. |
| `sha256` | TEXT | Yes | Exactly 64 lowercase hexadecimal characters. |
| `size_bytes` | BIGINT | Yes | Positive file size from the manifest. |
| `downloaded_at` | TIMESTAMPTZ | Yes | Download timestamp. |
| `registered_at` | TIMESTAMPTZ | Yes | Registration timestamp, defaulting to the current transaction timestamp. |

`UNIQUE (dataset, source_key, sha256)` prevents duplicate registration of the same asset content. Primary and unique keys supply the registry indexes. Foreign keys check file identity. The future loader validates which dataset family each role may reference.

## Staging

Each staging table has required columns `source_file_id BIGINT` referencing `core.source_file` and `source_row_number BIGINT` greater than zero. Their combination is the primary key and provides the only staging index. Record numbers count parsed CSV records from one and exclude the ONSPD header. Each publisher field is nullable `TEXT`, which preserves leading zeros and unexpected values.

| Table | Grain and purpose | Publisher columns in source order |
| --- | --- | --- |
| `staging.price_paid` | One record from a headerless property file. Preserves source transaction and address fields. | `transaction_id`, `price`, `transfer_date`, `postcode`, `property_type`, `old_new`, `duration`, `paon`, `saon`, `street`, `locality`, `town_city`, `district`, `county`, `ppd_category`, `record_status` |
| `staging.cpih` | One physical record in an L522 CSV, including metadata and every observation frequency. | `label`, `value` |
| `staging.postcode_directory` | One record in the national ONSPD CSV. Retains all published fields. | All 53 fields from `pcd7` through `ruc21ind` in [source column order](data_dictionary.md#ons-postcode-directory-may-2026). |

## `core.dim_geography`

One normalized unit postcode per ONSPD file. It gives each matched transaction release-specific geographic context.

| Column | PostgreSQL type | Required | Meaning or constraint |
| --- | --- | --- | --- |
| `source_file_id` | BIGINT | Yes | FK to the ONSPD file registry row. Part of the PK. |
| `normalized_postcode` | TEXT | Yes | Part of the PK. Nonempty and equal to the uppercase, whitespace-free display value. |
| `display_postcode` | TEXT | Yes | `pcds` from ONSPD. Padded formats stay in staging. |
| `introduction_month` | DATE | No | First day of the most recent introduction month. |
| `termination_month` | DATE | No | First day of the most recent termination month. Blank source values describe current postcodes. |
| `country_code` | TEXT | No | `ctry25cd` country or dependency code. |
| `region_code` | TEXT | No | `rgn25cd` region or source pseudo code. |
| `local_authority_code` | TEXT | No | `lad25cd` local authority district or equivalent code. |

Lifecycle dates must be finite first-of-month dates when present, and termination cannot precede introduction when both are present. The primary key is `(source_file_id, normalized_postcode)`. A secondary index covers release, country and region. Geography codes remain attributes. Validate published code files before adding separate country, region or district references. Area, district and sector can be derived in analytics.

## `core.dim_inflation`

One monthly L522 observation per file snapshot. It supplies the published decimal index used in later price adjustments.

| Column | PostgreSQL type | Required | Meaning or constraint |
| --- | --- | --- | --- |
| `source_file_id` | BIGINT | Yes | FK to the L522 file registry row. Part of the PK. |
| `month_start` | DATE | Yes | First day of a finite calendar month. Part of the PK. |
| `index_value` | NUMERIC | Yes | Positive, finite L522 index with 2015 = 100. |

The primary key `(source_file_id, month_start)` supplies the only dimension index. The series is fixed to L522 by the source contract. Release validation and selection of the March 2026 reference value happen in the future loader and analytics.

## `core.dim_property_type`

One row per publisher property type code. It provides readable labels and a constrained lookup for recognized types.

| Column | PostgreSQL type | Required | Meaning or constraint |
| --- | --- | --- | --- |
| `property_type_code` | TEXT | Yes | PK, constrained to D, S, T, F or O. |
| `property_type_name` | TEXT | Yes | Unique, nonblank display label. |

The two keys supply both indexes. A future loader seeds Detached, Semi-detached, Terraced, Flat/maisonette and Other before promoting facts. For an unfamiliar type, retain the source value in staging and record the missing dimension link.

## `core.fact_transactions`

One typed row per published record within one Price Paid file. An analyst chooses the intended file snapshots before aggregating. Unresolved attributes still count as source transactions.

| Column | PostgreSQL type | Required | Meaning or constraint |
| --- | --- | --- | --- |
| `source_file_id` | BIGINT | Yes | FK to the Price Paid file registry row. Part of the PK. |
| `source_row_number` | BIGINT | Yes | Positive logical record number. Part of the PK. |
| `source_transaction_id` | UUID | No | Parsed publisher ID. Indexed and intentionally nonunique. |
| `price_gbp` | BIGINT | No | Nominal whole-pound price, including unusual integers. |
| `transfer_date` | DATE | No | Finite completion date if parsed. |
| `transaction_month` | DATE, generated | No | First day of the transfer month if the date was resolved. |
| `original_postcode` | TEXT | No | Price Paid postcode as received. |
| `normalized_postcode` | TEXT | Conditional | Uppercase source postcode with whitespace removed. Null when the source value is blank. The database checks consistency. |
| `postcode_match_status` | TEXT | Yes | MATCHED or UNMATCHED_POSTCODE requires a normalized value. MISSING_POSTCODE requires null. |
| `geography_source_file_id` | BIGINT | Yes | FK to the consulted ONSPD file even if the match is unresolved. |
| `matched_postcode` | TEXT, generated | Conditional | The normalized value for MATCHED, otherwise null. It references geography together with the geography file ID. |
| `inflation_source_file_id` | BIGINT | No | CPIH snapshot used for an observation. A non-null value requires a transfer date and references the inflation dimension with the derived month. |
| `property_type_code` | TEXT | No | FK to the property type dimension when recognized. |
| `old_new_code`, `tenure_code` | TEXT | No | Publisher new-build and tenure values. |
| `ppd_category`, `record_status` | TEXT | No | Source codes for population selection and revision analysis. |

The primary key `(source_file_id, source_row_number)` is the fact replay key and its only uniqueness constraint. PostgreSQL's `MATCH SIMPLE` permits a composite foreign key with a null component. The generated geography key is null for unresolved statuses. An unresolved CPIH match has a null CPIH file ID. A check prevents a non-null CPIH file ID from bypassing validation through a null transfer month. [Foreign key null handling](https://www.postgresql.org/docs/current/ddl-constraints.html#DDL-CONSTRAINTS-FK) · [Generated columns](https://www.postgresql.org/docs/current/ddl-generated-columns.html)

Source address fields stay in staging. The extra fact indexes cover transfer date, matched geography by release and date, resolved inflation month by release, and publisher UUID. See the [database design](database_design.md) for indexing rationale, business policies and setup.
