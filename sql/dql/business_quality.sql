-- Category and geography status counts for the entire selected source population.
-- Join only source approval, not geography, so unmatched sales remain in the
-- denominator. Output year/category counts supports A-versus-ALL comparisons.
SELECT a.sale_year, f.ppd_category, COUNT(*) AS transaction_count,
       COUNT(*) FILTER (WHERE f.price_gbp >= 100000000) AS extreme_count,
       COUNT(*) FILTER (WHERE f.postcode_match_status = 'MISSING_POSTCODE') AS missing_count,
       COUNT(*) FILTER (WHERE f.postcode_match_status = 'UNMATCHED_POSTCODE') AS unmatched_count
FROM core.fact_transactions AS f
JOIN analytics.vw_approved_property_sources AS a ON a.source_file_id = f.source_file_id
WHERE a.year_status = 'COMPLETE' AND a.sale_year BETWEEN 1995 AND 2025
GROUP BY a.sale_year, f.ppd_category
ORDER BY a.sale_year, f.ppd_category;
