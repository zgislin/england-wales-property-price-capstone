-- Run against property_capstone_dev in DBeaver. These are read-only checks.
-- A read-only transaction protects the loaded release during manual inspection.
BEGIN TRANSACTION READ ONLY;

-- Count gaps without dropping unresolved sales, and check that the shared real
-- price reference is the same for every approved transaction.
SELECT year_status, COUNT(*) AS transactions, COUNT(sale_cpih) AS monthly_matches,
       COUNT(*) FILTER (WHERE ppd_category = 'B') AS category_b,
       COUNT(*) FILTER (WHERE postcode_match_status = 'MISSING_POSTCODE') AS missing_postcode,
       COUNT(*) FILTER (WHERE postcode_match_status = 'UNMATCHED_POSTCODE') AS unmatched_postcode,
       COUNT(*) FILTER (WHERE country_name IS NULL) AS missing_country,
       MIN(reference_cpih) AS min_reference_cpih, MAX(reference_cpih) AS max_reference_cpih
FROM analytics.vw_property_transactions
GROUP BY year_status ORDER BY year_status;

-- Verify complete source bundles were selected before trusting annual totals.
SELECT sale_year, year_status, COUNT(*) AS files
FROM analytics.vw_approved_property_sources
GROUP BY sale_year, year_status ORDER BY sale_year;

-- Trace one source position through the monthly inflation adjustment.
SELECT nominal_price_gbp, sale_cpih, reference_cpih, ROUND(real_price_gbp, 2) AS real_price_gbp
FROM analytics.vw_property_transactions
WHERE source_key = 'price_paid/pp-2025.csv' AND source_row_number = 1;

-- Compare Category A with ALL using independently calculated national medians.
SELECT population, transaction_count, median_nominal_gbp, median_real_gbp, low_volume
FROM analytics.vw_annual_national WHERE sale_year = 2025 ORDER BY population;

-- Keep unresolved country groups visible with NULL names ordered last.
SELECT group_name, transaction_count, median_real_gbp
FROM analytics.vw_annual_country
WHERE sale_year = 2025 AND population = 'A' ORDER BY group_name NULLS LAST;

-- The shared growth function requires both complete endpoints and flags thin data.
SELECT * FROM analytics.long_term_growth(1995, 2025, 'region', 'A')
ORDER BY real_rank NULLS LAST, group_name;

-- Finish the inspection transaction without mutating the release.
COMMIT;
