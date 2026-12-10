# SQL practice with the property capstone

Run these read-only exercises in DBeaver on `property_capstone_dev`. For interview practice, explain the grain of each result, the denominator, and which rows a join can remove.

## 1. SELECT and WHERE

Find the first three selected 2025 transactions in file order. Explain why file ID and row number identify a row within the selected snapshot.

```sql
SELECT source_file_id, source_row_number, transfer_date, nominal_price_gbp
FROM analytics.vw_property_transactions
WHERE source_key = 'price_paid/pp-2025.csv'
ORDER BY source_row_number
LIMIT 3;
```

## 2. Aggregation and conditional counts

Count postcode exceptions in 2025 by category. Explain how counting every row differs from counting only non-null normalized postcodes.

```sql
SELECT ppd_category, COUNT(*) AS sales,
       COUNT(*) FILTER (WHERE postcode_match_status = 'MISSING_POSTCODE') AS missing,
       COUNT(*) FILTER (WHERE postcode_match_status = 'UNMATCHED_POSTCODE') AS unmatched
FROM analytics.vw_property_transactions
WHERE sale_year = 2025
GROUP BY ppd_category
ORDER BY ppd_category;
```

The two categories should sum to 1,004,363 sales, 2,590 missing postcodes, and 229 unmatched postcodes.

## 3. JOIN and NULLIF

Reproduce the inflation adjustment for the first selected 2025 record. Explain why the CPIH join uses both a file ID and a month.

```sql
SELECT f.price_gbp, sale.index_value AS sale_index, ref.index_value AS reference_index,
       ROUND(f.price_gbp::NUMERIC * ref.index_value / NULLIF(sale.index_value, 0), 2) AS real_price
FROM core.fact_transactions AS f
JOIN core.source_file AS s ON s.source_file_id = f.source_file_id
JOIN analytics.vw_approved_property_sources AS approved ON approved.source_file_id = f.source_file_id
LEFT JOIN core.dim_inflation AS sale
  ON (sale.source_file_id, sale.month_start) = (f.inflation_source_file_id, f.transaction_month)
LEFT JOIN core.dim_inflation AS ref
  ON ref.source_file_id = sale.source_file_id AND ref.month_start = DATE '2026-03-01'
WHERE s.source_key = 'price_paid/pp-2025.csv' AND f.source_row_number = 1;
```

Expect £647,884.06. Explain which cases an inner join would remove.

## 4. HAVING and median

Find the 20 most active Category A postcode sectors with at least 30 sales. Compare them against the sector view. Explain why summing both reporting populations would count Category A twice.

```sql
SELECT postcode_sector, COUNT(*) AS sales,
       PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY nominal_price_gbp) AS median_nominal
FROM analytics.vw_property_transactions
WHERE sale_year = 2025 AND ppd_category = 'A' AND postcode_sector IS NOT NULL
GROUP BY postcode_sector
HAVING COUNT(*) >= 30
ORDER BY sales DESC, postcode_sector
LIMIT 20;
```

## 5. CTEs and LAG

Calculate real median growth using the national cache. Then exclude 2024 inside the CTE and verify that 2025 growth becomes null.

```sql
WITH previous AS (
    SELECT sale_year, median_real_gbp,
           LAG(sale_year) OVER (ORDER BY sale_year) AS prior_year,
           LAG(median_real_gbp) OVER (ORDER BY sale_year) AS prior_median
    FROM analytics.mv_annual_national
    WHERE population = 'A' AND year_status = 'COMPLETE'
)
SELECT sale_year,
       CASE WHEN sale_year = prior_year + 1
            THEN analytics.price_growth(median_real_gbp, prior_median) END AS yoy_real_pct
FROM previous
ORDER BY sale_year;
```

## 6. RANK, DENSE_RANK and execution plans

Rank regional real price growth from 1995 to 2025. Explain why the unresolved group can have a growth calculation and no rank. Build a three-row VALUES fixture with two equal scores to show the difference between the two ranks.

```sql
SELECT group_name, start_count, end_count, real_growth_pct, real_rank, real_dense_rank
FROM analytics.long_term_growth(1995, 2025, 'region', 'A')
ORDER BY real_rank NULLS LAST, group_name;
```

Finally, use `EXPLAIN (ANALYZE, BUFFERS)` on the 2025 national view and its materialised version. Identify the ordinary view's large sort and compare both execution times. Explain one limitation of assigning historical sales to May 2026 geography.
