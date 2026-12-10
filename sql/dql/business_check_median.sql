-- Independent endpoint median check with price frequencies and integer ranks.
-- Read the middle positions directly instead of calling PERCENTILE_CONT.
WITH frequencies AS (
    SELECT p.sale_year, pop.population, measure.metric, measure.amount, COUNT(*) AS frequency
    FROM analytics.vw_property_transactions AS p
    CROSS JOIN LATERAL (
        SELECT 'ALL' AS population
        UNION ALL SELECT 'A' WHERE p.ppd_category = 'A'
    ) AS pop
    CROSS JOIN LATERAL (
        VALUES ('nominal', p.nominal_price_gbp), ('real_pence', ROUND(p.real_price_gbp * 100)::BIGINT)
    ) AS measure(metric, amount)
    WHERE p.year_status = 'COMPLETE' AND p.sale_year IN (1995, 2025)
      AND measure.amount IS NOT NULL
    GROUP BY p.sale_year, pop.population, measure.metric, measure.amount
), rank_positions AS (
    SELECT *, SUM(frequency) OVER (PARTITION BY sale_year, population, metric ORDER BY amount) AS running_count,
           SUM(frequency) OVER (PARTITION BY sale_year, population, metric)::BIGINT AS total_count
    FROM frequencies
)
SELECT sale_year, population, metric,
       ((MIN(amount) FILTER (WHERE running_count >= (total_count + 1) / 2))::NUMERIC
           + MIN(amount) FILTER (WHERE running_count >= (total_count + 2) / 2)) / 2
       / CASE WHEN metric = 'real_pence' THEN 100 ELSE 1 END AS median_gbp
FROM rank_positions
GROUP BY sale_year, population, metric
ORDER BY sale_year, population, metric;
