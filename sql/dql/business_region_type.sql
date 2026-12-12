-- Select an interpretable regional property-mix comparison and keep it to one year.
-- Calculate a median from individual 2025 Category A sales for each region/type,
-- not an average of type medians. Round each real sale to pence consistently.
-- A 30-sale minimum avoids comparing very small property-mix samples.
SELECT region_code, region_name, property_type_code, property_type_name,
       COUNT(*) AS transaction_count,
       (PERCENTILE_CONT(0.5) WITHIN GROUP (
           ORDER BY ROUND(real_price_gbp * 100)::BIGINT))::NUMERIC / 100 AS median_real_gbp
FROM analytics.vw_property_transactions
WHERE year_status = 'COMPLETE' AND sale_year = 2025 AND ppd_category = 'A'
  AND region_code IN ('E12000001', 'E12000007', 'W99999999')
GROUP BY region_code, region_name, property_type_code, property_type_name
HAVING COUNT(*) >= 30
ORDER BY region_name, property_type_code;
