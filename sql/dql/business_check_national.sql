-- Recalculate the two source-derived endpoints independently of the cache.
-- Join on the full annual grain so each live row compares with one cached row.
-- IS NOT DISTINCT FROM makes matching NULL statistics equal in the boolean result.
SELECT live.sale_year, live.population,
       live.transaction_count, live.real_price_count,
       live.median_nominal_gbp, live.median_real_gbp,
       (live.transaction_count, live.real_price_count, live.median_nominal_gbp,
        live.median_real_gbp, live.mean_nominal_gbp, live.mean_real_gbp)
       IS NOT DISTINCT FROM
       (cached.transaction_count, cached.real_price_count, cached.median_nominal_gbp,
        cached.median_real_gbp, cached.mean_nominal_gbp, cached.mean_real_gbp) AS exact_match
FROM analytics.vw_annual_national AS live
JOIN analytics.mv_annual_national AS cached USING (sale_year, population, year_status)
WHERE live.year_status = 'COMPLETE' AND live.sale_year IN (1995, 2025)
ORDER BY live.population, live.sale_year;
