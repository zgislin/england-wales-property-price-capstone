# Full-scale PostgreSQL ingestion plan

The [initial loader](data_ingestion.md) proves the bulk COPY, typed promotion and reconciliation pattern at about one million property rows. Its registry guard accepts only the initial three-snapshot set, and its single transaction covers all inputs. Adapt this scope and validate a historical pilot before an approved full load. This phase acquired and profiled files outside PostgreSQL.

## Process one reporting year at a time

1. Read the approved checksum selection for one year and verify each file. For a split year, include both files in one batch. Reuse the CPIH and postcode dimensions and leave the existing 2025 records in place.
2. Open one transaction for the year. Acquire the project load lock, register the snapshot IDs and stream the original rows into staging with PostgreSQL COPY. Keep source file and row numbers. Promote facts using the existing set-based joins scoped to the selected CPIH and ONSPD releases.
3. Reconcile staged and fact counts, status and category distributions, dates, CPIH coverage, postcode statuses and duplicate diagnostics before committing. Investigate profile exceptions under an agreed handling policy and retain the original rows. A failed year rolls back independently of previously committed years.
4. Persist batch results, exact checksums and validation totals before approving a year for analytics. A retry of an approved checksum set verifies and skips existing rows. A revised or partial set needs an explicit transition. Publish the reporting selection separately from facts so old and replacement data can coexist without double-counting.

Use COPY and compare existing row streaming with buffered CSV blocks on an approved pilot. Indexes accelerate joins and filters but also require maintenance as each row is inserted. Keep primary and unique lookup keys and preserve the existing 2025 indexes. Measure COPY and promotion durations, index sizes, plans, write-ahead log (WAL) growth and temporary disk usage. Run ANALYZE after representative batches. Consider targeted work-memory adjustments only with measured plans. A setting can apply per sort or hash operation and per worker, multiplying memory consumption. [PostgreSQL resource settings](https://www.postgresql.org/docs/current/runtime-config-resource.html)

## Capacity and match quality

The live 2025 tables measured 193.72 MB of staging heap, 146.17 MB of fact heap, and 177.88 MB of property indexes. At similar width and index density, 30–34 million additional rows would need roughly **5.8–6.6 GB staging**, **4.4–5.0 GB core**, and **5.3–6.0 GB indexes**. Budget a separate **15–25 GB provisional allowance** for WAL, temporary files, retries and maintenance. These are planning ranges. WAL retention, checkpoint configuration and concurrent work affect peak usage.

The measured 1995–2024 count is **30,254,396**. Scaling the measured 2025 table sizes to that count gives approximately **5.84 GB staging heap**, **4.40 GB fact heap** and **5.36 GB indexes**, before WAL and temporary space. Reconcile the **1,191 same-year payloads shared across split files** and the early Category B observations before approving a reporting population. No repeated UUIDs were observed, but keep snapshot-scoped keys and retain separate source rows while investigating. [Measured historical profile](historical_data_profile.md)

May 2026 ONSPD includes terminated postcodes. A normalized key match confirms membership in that release. It cannot establish historical geography after postcode reuse or boundary changes. Use date diagnostics, report unresolved rates by year, and agree whether reporting uses historical or current boundaries. Keep unresolved facts in the denominator and mark geography as unknown. [Relationship assessment](dataset_relationships.md)
