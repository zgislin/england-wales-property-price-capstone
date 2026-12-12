-- Country medians come directly from country sales, never from regional medians.
-- Both populations at endpoints allow a like-for-like sensitivity check.
-- Output grain is reporting level/year/population/group. UNION ALL preserves the
-- distinct levels without paying for deduplication of already grouped results.
SELECT 'country' AS reporting_level, sale_year, population, group_key, group_name,
       transaction_count, median_nominal_gbp, median_real_gbp, mean_nominal_gbp
FROM analytics.vw_annual_country
WHERE year_status = 'COMPLETE' AND sale_year IN (1995, 2021, 2025)
UNION ALL
SELECT 'property_type', sale_year, population, group_key, group_name,
       transaction_count, median_nominal_gbp, median_real_gbp, mean_nominal_gbp
FROM analytics.vw_annual_property_type
WHERE year_status = 'COMPLETE' AND sale_year BETWEEN 1995 AND 2025
  AND (population = 'A' OR sale_year IN (1995, 2021, 2025))
ORDER BY 1, 3, 4 NULLS LAST, 2;
