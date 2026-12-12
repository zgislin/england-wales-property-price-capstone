-- Run against property_capstone_dev. All statements are read-only.
-- history_audit.py splits this file at semicolons, so keep comments free of them.
-- Read-only mode makes accidental data changes fail during manual inspection.
BEGIN TRANSACTION READ ONLY;

-- Establish the loaded fact population and its date coverage before grouping it.
SELECT CURRENT_DATABASE() AS database_name, COUNT(*) AS transactions,
       MIN(transfer_date) AS earliest_date, MAX(transfer_date) AS latest_date
FROM core.fact_transactions;

-- One row per observed sale year exposes gaps and implausible range endpoints.
SELECT EXTRACT(YEAR FROM transfer_date)::INTEGER AS year,
       COUNT(*) AS transactions, MIN(transfer_date) AS earliest_date,
       MAX(transfer_date) AS latest_date, MIN(price_gbp) AS lowest_price,
       MAX(price_gbp) AS highest_price
FROM core.fact_transactions
GROUP BY 1
ORDER BY 1;

-- Compute exact annual medians from price frequencies using integer rank positions.
-- Price frequencies preserve the two middle observations with fewer sort rows.
WITH frequencies AS (
    SELECT EXTRACT(YEAR FROM transfer_date)::INTEGER AS year, price_gbp, COUNT(*) AS frequency
    FROM core.fact_transactions
    GROUP BY 1, 2
), ranks AS (
    SELECT year, price_gbp,
           SUM(frequency) OVER (PARTITION BY year ORDER BY price_gbp) AS seen,
           SUM(frequency) OVER (PARTITION BY year)::BIGINT AS total
    FROM frequencies
)
SELECT year,
       (MIN(price_gbp) FILTER (WHERE seen >= (total + 1) / 2)::NUMERIC
        + MIN(price_gbp) FILTER (WHERE seen >= (total + 2) / 2)) / 2 AS median_price
FROM ranks GROUP BY year ORDER BY year;

-- Keep missing input separate from a nonblank postcode absent from the directory.
SELECT postcode_match_status, COUNT(*) AS transactions
FROM core.fact_transactions
GROUP BY postcode_match_status
ORDER BY postcode_match_status;

-- LEFT JOIN retains every fact while unique reference keys prevent row growth.
-- Count matched dimension keys, and guard percentages when no facts are loaded.
SELECT COUNT(*) AS joined_rows,
       COUNT(i.month_start) AS monthly_matches,
       COUNT(g.normalized_postcode) AS postcode_matches,
       ROUND(100.0 * COUNT(i.month_start) / NULLIF(COUNT(*), 0), 6) AS inflation_match_pct,
       ROUND(100.0 * COUNT(g.normalized_postcode) / NULLIF(COUNT(*), 0), 6) AS postcode_match_pct
FROM core.fact_transactions AS f
LEFT JOIN core.dim_geography AS g
  ON (g.source_file_id, g.normalized_postcode) = (f.geography_source_file_id, f.matched_postcode)
LEFT JOIN core.dim_inflation AS i
  ON (i.source_file_id, i.month_start) = (f.inflation_source_file_id, f.transaction_month);

-- Category B and extreme prices remain auditable instead of being removed.
SELECT ppd_category, COUNT(*) AS transactions,
       COUNT(*) FILTER (WHERE price_gbp >= 100000000) AS prices_at_least_100m
FROM core.fact_transactions
GROUP BY ppd_category
ORDER BY ppd_category;

-- The source-position primary key should make this diagnostic return no rows.
SELECT source_file_id, source_row_number, COUNT(*) AS occurrences
FROM core.fact_transactions
GROUP BY source_file_id, source_row_number
HAVING COUNT(*) > 1
LIMIT 20;

-- Count duplicate UUID groups, while leaving raw IDs out of this report.
-- A repeated UUID can be a snapshot revision, so this is a review count.
SELECT COUNT(*) AS duplicate_uuid_groups
FROM (
    SELECT source_transaction_id
    FROM core.fact_transactions
    WHERE source_transaction_id IS NOT NULL
    GROUP BY source_transaction_id
    HAVING COUNT(*) > 1
) AS duplicates;

-- Immutable file identity ties the loaded records back to their source bytes.
SELECT dataset, release_label, source_key, sha256, size_bytes
FROM core.source_file ORDER BY dataset, release_label, source_key;

-- Independent scalar counts avoid a cross join that would multiply table sizes.
SELECT (SELECT COUNT(*) FROM staging.price_paid) AS staged_property_rows,
       (SELECT COUNT(*) FROM core.dim_geography) AS postcode_rows,
       (SELECT COUNT(*) FROM core.dim_inflation) AS cpih_rows,
       (SELECT COUNT(*) FROM core.dim_property_type) AS property_types;

-- Representative reporting query for one complete year.
-- Half-open date bounds can use the date index. Label unresolved geography so
-- those transactions remain in the grouped output rather than disappearing.
SELECT COALESCE(g.country_code, 'UNRESOLVED') AS country_code,
       f.property_type_code, COUNT(*) AS transactions
FROM core.fact_transactions AS f
LEFT JOIN core.dim_geography AS g
  ON (g.source_file_id, g.normalized_postcode) = (f.geography_source_file_id, f.matched_postcode)
WHERE f.transfer_date >= DATE '2025-01-01' AND f.transfer_date < DATE '2026-01-01'
GROUP BY 1, 2 ORDER BY 1, 2;

-- Database size provides the broad storage figure before per-table inspection.
SELECT PG_DATABASE_SIZE(CURRENT_DATABASE()) AS database_bytes;

-- Separate table and index storage to explain where the loaded data uses space.
SELECT n.nspname AS schema_name, c.relname AS table_name,
       PG_TABLE_SIZE(c.oid) AS table_bytes, PG_INDEXES_SIZE(c.oid) AS indexes_bytes,
       PG_TOTAL_RELATION_SIZE(c.oid) AS total_bytes
FROM pg_class AS c
JOIN pg_namespace AS n ON n.oid = c.relnamespace
WHERE n.nspname IN ('staging', 'core') AND c.relkind = 'r'
ORDER BY 1, 2;

-- Resolve catalog object IDs to names for a readable per-index size inventory.
SELECT ns.nspname AS schema_name, tab.relname AS table_name, idx.relname AS index_name,
       PG_RELATION_SIZE(idx.oid) AS index_bytes
FROM pg_index AS i
JOIN pg_class AS tab ON tab.oid = i.indrelid
JOIN pg_class AS idx ON idx.oid = i.indexrelid
JOIN pg_namespace AS ns ON ns.oid = tab.relnamespace
WHERE ns.nspname IN ('staging', 'core')
ORDER BY 1, 2, 3;

-- End the read-only inspection transaction without changing any data.
COMMIT;
