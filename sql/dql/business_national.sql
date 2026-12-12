-- Use the national cache, whose medians were calculated from individual transactions.
-- One row per complete year/population supplies prices, volume and growth.
-- Partition by population to avoid crossing A/ALL series, and require adjacent
-- years for YoY values. FIRST_VALUE supplies the 1995 baseline within each series.
WITH history AS (
    SELECT sale_year, population, transaction_count, median_nominal_gbp,
           mean_nominal_gbp, median_real_gbp, mean_real_gbp,
           LAG(sale_year) OVER annual AS previous_year,
           LAG(transaction_count) OVER annual AS previous_count,
           LAG(median_nominal_gbp) OVER annual AS previous_nominal,
           LAG(median_real_gbp) OVER annual AS previous_real,
           FIRST_VALUE(median_nominal_gbp) OVER annual AS first_nominal,
           FIRST_VALUE(median_real_gbp) OVER annual AS first_real
    FROM analytics.mv_annual_national
    WHERE year_status = 'COMPLETE' AND sale_year BETWEEN 1995 AND 2025
    WINDOW annual AS (PARTITION BY population ORDER BY sale_year)
)
SELECT sale_year, population, transaction_count, median_nominal_gbp, mean_nominal_gbp,
       median_real_gbp, mean_real_gbp,
       CASE WHEN sale_year = previous_year + 1 THEN transaction_count - previous_count END AS volume_change,
       CASE WHEN sale_year = previous_year + 1
            THEN analytics.price_growth(transaction_count, previous_count) END AS volume_yoy_pct,
       CASE WHEN sale_year = previous_year + 1
            THEN analytics.price_growth(median_nominal_gbp, previous_nominal) END AS nominal_yoy_pct,
       CASE WHEN sale_year = previous_year + 1
            THEN analytics.price_growth(median_real_gbp, previous_real) END AS real_yoy_pct,
       median_nominal_gbp - first_nominal AS nominal_change_gbp,
       median_real_gbp - first_real AS real_change_gbp,
       analytics.price_growth(median_nominal_gbp, first_nominal) AS nominal_growth_pct,
       analytics.price_growth(median_real_gbp, first_real) AS real_growth_pct
FROM history
ORDER BY population, sale_year;
