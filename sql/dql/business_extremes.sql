-- A read-only illustration of mean sensitivity. Reporting populations stay unchanged.
-- Output compares all 2025 sales with an illustrative below-100m subset side by
-- side, making the effect of extremes visible without redefining official totals.
SELECT COUNT(*) AS full_count, COUNT(*) FILTER (WHERE nominal_price_gbp >= 100000000) AS extreme_count,
       ROUND(AVG(nominal_price_gbp), 2) AS full_mean,
       ROUND(AVG(nominal_price_gbp) FILTER (WHERE nominal_price_gbp < 100000000), 2) AS illustrative_mean,
       PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY nominal_price_gbp)::NUMERIC AS full_median,
       (PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY nominal_price_gbp)
           FILTER (WHERE nominal_price_gbp < 100000000))::NUMERIC AS illustrative_median
FROM analytics.vw_property_transactions
WHERE sale_year = 2025 AND year_status = 'COMPLETE';
