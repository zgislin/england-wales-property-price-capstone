-- Bind the compact country/type export as a JSON array. No fact tables need rereading.
-- Compare 1995 and 2021 with 2025 within the same level/population/group key.
-- NULL-safe key equality keeps the unresolved group available for quality review.
-- Endpoint counts flag thin comparisons without removing their reported values.
WITH annual AS (
    SELECT *
    FROM JSONB_TO_RECORDSET(%(annual)s) AS price(
        reporting_level TEXT, sale_year INTEGER, population TEXT, group_key TEXT, group_name TEXT,
        transaction_count BIGINT, median_nominal_gbp NUMERIC, median_real_gbp NUMERIC
    )
)
SELECT earlier.reporting_level, earlier.sale_year AS start_year, later.sale_year AS end_year,
       earlier.population, earlier.group_key, earlier.group_name,
       earlier.transaction_count AS start_count, later.transaction_count AS end_count,
       earlier.median_nominal_gbp AS start_nominal_gbp, later.median_nominal_gbp AS end_nominal_gbp,
       earlier.median_real_gbp AS start_real_gbp, later.median_real_gbp AS end_real_gbp,
       later.median_nominal_gbp - earlier.median_nominal_gbp AS nominal_change_gbp,
       later.median_real_gbp - earlier.median_real_gbp AS real_change_gbp,
       analytics.price_growth(later.median_nominal_gbp, earlier.median_nominal_gbp) AS nominal_growth_pct,
       analytics.price_growth(later.median_real_gbp, earlier.median_real_gbp) AS real_growth_pct,
       LEAST(earlier.transaction_count, later.transaction_count) < 30 AS low_volume
FROM annual AS earlier
JOIN annual AS later
  ON later.reporting_level = earlier.reporting_level AND later.population = earlier.population
 AND later.group_key IS NOT DISTINCT FROM earlier.group_key
WHERE earlier.sale_year IN (1995, 2021) AND later.sale_year = 2025
ORDER BY earlier.reporting_level, earlier.population, earlier.group_key NULLS LAST, earlier.sale_year;
