-- Cache one row per hierarchy key/year/population for interactive postcode charts.
-- GROUPING SETS computes each level from transactions, never from child medians.
-- ALL includes every category; A adds a second contribution for Category A only.
-- Real medians use transaction prices rounded to pence before interpolation;
-- real means average transaction prices rounded to pence, then round the result.
CREATE MATERIALIZED VIEW IF NOT EXISTS analytics.mv_postcode_annual AS
SELECT CASE WHEN GROUPING(postcode_district) = 1 THEN 'area'
            WHEN GROUPING(postcode_sector) = 1 THEN 'district'
            ELSE 'sector' END AS level,
       -- Empty components make a stable non-NULL key for rolled-up/unknown groups.
       COALESCE(postcode_area, '') AS area,
       COALESCE(postcode_district, '') AS district,
       COALESCE(postcode_sector, '') AS sector,
       sale_year, pop.population, COUNT(*) AS transaction_count,
       (PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY nominal_price_gbp))::numeric AS median_nominal_gbp,
       (PERCENTILE_CONT(0.5) WITHIN GROUP
           (ORDER BY ROUND(real_price_gbp * 100)::bigint))::numeric / 100 AS median_real_gbp,
       ROUND(AVG(nominal_price_gbp), 2) AS mean_nominal_gbp,
       ROUND(AVG(ROUND(real_price_gbp, 2)), 2) AS mean_real_gbp
FROM analytics.vw_property_transactions
CROSS JOIN LATERAL (
    SELECT 'ALL'::text AS population
    UNION ALL SELECT 'A'::text WHERE ppd_category = 'A'
) pop
WHERE year_status = 'COMPLETE' AND sale_year BETWEEN 1995 AND 2025
GROUP BY sale_year, pop.population, GROUPING SETS (
    (postcode_area), (postcode_area, postcode_district),
    (postcode_area, postcode_district, postcode_sector)
)
-- Retain unresolved sales once at area level so national counts still reconcile.
HAVING postcode_area IS NOT NULL OR GROUPING(postcode_district) = 1
WITH NO DATA;

-- The full grain prevents duplicates and serves exact hierarchy-series lookups.
CREATE UNIQUE INDEX IF NOT EXISTS mv_postcode_annual_key
    ON analytics.mv_postcode_annual (level, area, district, sector, population, sale_year);
