# Historical database performance

## Analytical layer benchmark

Before building a cache, the PostgreSQL volume had **112.97 GB** free and the database occupied **17.76 GB**. Query elapsed time is client-observed. EXPLAIN time is the server's separately measured execution.

| Ordinary analytical query | Elapsed seconds | EXPLAIN ANALYZE seconds |
| --- | ---: | ---: |
| Full foundational coverage and quality reconciliation | 100.38 | |
| 2025 national medians for both populations | 10.17 | 10.16 |
| Count reconciliation for 2025 Category A regions | 4.95 | |
| 2025 Category A sector coverage and real medians | 12.16 | 12.38 |
| Category A regional growth, 1995 to 2025 | 14.90 | 16.28 |
| Complete-year national coverage and real medians | 197.57 | |

EXPLAIN showed an external merge sort using about **94 MB** of disk for the one-year national query. Sector and endpoint growth plans built a hash table from approximately **2.73 million geography rows**, spilling into 32 batches. The endpoint growth plan also sorted roughly **1.63 million eligible sales**.

The national summary is small relative to the input and useful for repeated trend queries. Region, country, type and postcode summaries remain ordinary views. Benchmark filtered queries and their plans before adding further caches. [PostgreSQL materialized views](https://www.postgresql.org/docs/current/rules-materializedviews.html)

The first refresh of `analytics.mv_annual_national` took **733.96 seconds** and produced **62 rows** in **49,152 bytes**, including indexes. During the refresh, an observation found about **3.17 GB** of temporary sort files. For the same 2025 national query, server execution went from **10,159.880 ms** on the ordinary view to **0.038 ms** on the cache, with no temporary blocks during the cached read. Keep the cache for repeated national reads, and refresh it when the approved source selection changes. Its refresh cost makes it unsuitable for rebuilding on every report request.

## Preflight and oldest-year pilot

The local server reported PostgreSQL 19.0. Before the pilot, `property_capstone_dev` occupied **2,324,568,607 bytes**, with **126.83 GB** free on the volume hosting PostgreSQL. Windows reported about **16.94 GB** physical memory and **4.35 GB** available at the time of the preflight. The server's observed default `work_mem` was **4 MB**.

From the 2025 table measurements, the additional 1995–2024 load is estimated at **5.84 GB staging heap, 4.40 GB core heap, and 5.36 GB indexes**. The load reserves another **25 GB** for WAL, temporary work and operating headroom and checks space before each new year. WAL is PostgreSQL's record of pending and committed changes used for recovery. The final physical footprint can vary with index fill and concurrent server activity.

The pilot loaded 1995 because it exercises the oldest archived file, earliest required CPIH data and the strongest potential contrast with current postcode geography. It committed **797,173 rows in 146.70 seconds**, about **5,434 rows per second**. The full pilot command took **163.00 seconds**, including file verification and database preflight. The database grew to **2,730,834,463 bytes**, an increase of **406,265,856 bytes**. COPY staged the file in roughly 16 seconds. Fact promotion and reconciliation accounted for most of the remaining time.

The loader uses a transaction-local 96 MB work-memory setting for new batches. This affects sorts and hashes in that transaction and resets on commit or rollback. The existing indexes, server-wide settings and table layout are unchanged.

## Completed load and query timings

The 30 newly committed years contain **30,254,396** rows. Their transactions took **2 h 8 min 32.55 s** in total, approximately **3,923 rows per second**. The interval from pilot start through the end of the final ingest command was **2 h 16 min 2.71 s**, including repeated preflight checks, the controlled restart and gaps between commands. This interval excludes final verification and SQL audit time.

Database size grew from **2,324,568,607** to **17,762,581,023 bytes** after analysis and audit, an increase of **15,438,012,416 bytes**. The final replay preflight measured **112.73 GB** free on the PostgreSQL volume. PostgreSQL refreshed planner statistics for `staging.price_paid` and `core.fact_transactions` in **2.54 seconds**. [PostgreSQL ANALYZE](https://www.postgresql.org/docs/current/sql-analyze.html)

| Representative read-only query | Seconds |
| --- | ---: |
| Count transactions and date coverage | 5.56 |
| Annual counts and price and date ranges | 5.36 |
| Exact annual median prices | 14.96 |
| Full-population left joins to geography and CPIH | 19.47 |
| Duplicate publisher UUID check | 34.00 |
| 2025 counts by country and property type | 2.53 |

These are single measured runs after the load and ANALYZE. Cache and concurrent activity can change timings. See the [read-only verification SQL](../sql/dql/verify_history.sql) to rerun them.

### Table storage

| Table | Table bytes | Index bytes | Total bytes |
| --- | ---: | ---: | ---: |
| `core.dim_geography` | 256,114,688 | 110,370,816 | 366,485,504 |
| `core.dim_inflation` | 73,728 | 32,768 | 106,496 |
| `core.dim_property_type` | 16,384 | 32,768 | 49,152 |
| `core.fact_transactions` | 4,551,737,344 | 4,376,068,096 | 8,927,805,440 |
| `core.source_file` | 57,344 | 32,768 | 90,112 |
| `staging.cpih` | 81,920 | 40,960 | 122,880 |
| `staging.postcode_directory` | 1,345,282,048 | 86,016,000 | 1,431,298,048 |
| `staging.price_paid` | 6,040,887,296 | 986,824,704 | 7,027,712,000 |

### Individual indexes

| Table | Index | Bytes |
| --- | --- | ---: |
| `core.dim_geography` | `dim_geography_pkey` | 92,291,072 |
| `core.dim_geography` | `dim_geography_region_idx` | 18,079,744 |
| `core.dim_inflation` | `dim_inflation_pkey` | 32,768 |
| `core.dim_property_type` | `dim_property_type_pkey` | 16,384 |
| `core.dim_property_type` | `dim_property_type_property_type_name_key` | 16,384 |
| `core.fact_transactions` | `fact_transactions_geography_idx` | 1,605,943,296 |
| `core.fact_transactions` | `fact_transactions_inflation_idx` | 204,398,592 |
| `core.fact_transactions` | `fact_transactions_pkey` | 997,785,600 |
| `core.fact_transactions` | `fact_transactions_source_uuid_idx` | 1,322,082,304 |
| `core.fact_transactions` | `fact_transactions_transfer_date_idx` | 245,858,304 |
| `core.source_file` | `source_file_pkey` | 16,384 |
| `core.source_file` | `source_file_snapshot_key` | 16,384 |
| `staging.cpih` | `cpih_pkey` | 40,960 |
| `staging.postcode_directory` | `postcode_directory_pkey` | 86,016,000 |
| `staging.price_paid` | `price_paid_pkey` | 986,824,704 |

During the early load, PostgreSQL reported roughly 12.64 GB of full-page images out of 22.11 GB recorded in cumulative WAL statistics. These counters include earlier server activity. The load switched after 2002 to the optional tuning mode for LZ4 WAL compression and indexed staging scans. PostgreSQL restores both settings when each transaction ends. The 2002 batch took 473.04 seconds and the resumed 2003 batch took 383.99 seconds. Different files, cache conditions and index sizes make this an operational comparison rather than a controlled benchmark.
