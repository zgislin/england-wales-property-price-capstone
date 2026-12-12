-- Annual Category A trends and the alternate population at all comparison endpoints.
-- Compute endpoint growth once per population/region, then attach it to the
-- region's 2025 row. NULL-safe keys retain the unresolved region for review.
-- Rank only named regions with >=30 transactions at both long-term endpoints.
WITH annual AS (
    SELECT sale_year, population, group_key, group_name, transaction_count, median_nominal_gbp,
           median_real_gbp, mean_nominal_gbp
    FROM analytics.vw_annual_region
    WHERE year_status = 'COMPLETE' AND sale_year BETWEEN 1995 AND 2025
      AND (population = 'A' OR sale_year IN (1995, 2021, 2025))
), endpoints AS (
    SELECT population, group_key, group_name,
           MAX(transaction_count) FILTER (WHERE sale_year = 1995) AS count_1995,
           MAX(transaction_count) FILTER (WHERE sale_year = 2021) AS count_2021,
           MAX(transaction_count) FILTER (WHERE sale_year = 2025) AS count_2025,
           MAX(median_real_gbp) FILTER (WHERE sale_year = 1995) AS real_1995,
           MAX(median_real_gbp) FILTER (WHERE sale_year = 2021) AS real_2021,
           MAX(median_real_gbp) FILTER (WHERE sale_year = 2025) AS real_2025
    FROM annual
    GROUP BY population, group_key, group_name
), changes AS (
    SELECT *,
           analytics.price_growth(real_2025, real_1995) AS growth_long,
           analytics.price_growth(real_2025, real_2021) AS growth_recent
    FROM endpoints
), ranks AS (
    SELECT *, DENSE_RANK() OVER (PARTITION BY population ORDER BY
           CASE WHEN group_key IS NOT NULL AND count_1995 >= 30 AND count_2025 >= 30
                THEN growth_long END DESC NULLS LAST) AS relative_rank
    FROM changes
)
SELECT a.*, CASE WHEN a.sale_year = 2025 THEN r.real_2025 - r.real_1995 END AS real_change_gbp,
       CASE WHEN a.sale_year = 2025 THEN r.growth_long END AS real_growth_pct,
       CASE WHEN a.sale_year = 2025 THEN r.growth_recent END AS recent_real_growth_pct,
       CASE WHEN a.sale_year = 2025 AND a.group_key IS NOT NULL
                 AND r.count_1995 >= 30 AND r.count_2025 >= 30 THEN r.relative_rank END AS real_growth_rank
FROM annual AS a
JOIN ranks AS r ON r.population = a.population AND r.group_key IS NOT DISTINCT FROM a.group_key
ORDER BY a.population, a.group_key NULLS LAST, a.sale_year;
