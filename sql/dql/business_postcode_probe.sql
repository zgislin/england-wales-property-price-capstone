-- Benchmark a single complete year of wide sector medians before detailed analysis.
-- Return only group/count coverage to estimate the detailed query's work without
-- exporting every sector. COUNT(median_real_gbp) reveals missing real medians.
SELECT COUNT(*) AS group_count, SUM(transaction_count) AS transaction_count,
       COUNT(median_real_gbp) AS computed_sector_medians
FROM analytics.vw_annual_postcode_sector
WHERE sale_year = 2025 AND year_status = 'COMPLETE' AND population = 'A';
