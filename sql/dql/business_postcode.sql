-- Purposefully scan three complete years, rather than all 31 at detailed postcodes.
-- Each level's medians come from transactions at that level. Only named groups
-- with both endpoints and >=30 sales enter rankings. Keep excluded-group counts
-- in summary rows so a top/bottom list does not hide missing or thin evidence.
WITH annual AS (
    SELECT 'area' AS reporting_level, sale_year, group_key, transaction_count, median_real_gbp
    FROM analytics.vw_annual_postcode_area
    WHERE year_status = 'COMPLETE' AND population = 'A' AND sale_year IN (1995, 2021, 2025)
    UNION ALL
    SELECT 'district', sale_year, group_key, transaction_count, median_real_gbp
    FROM analytics.vw_annual_postcode_district
    WHERE year_status = 'COMPLETE' AND population = 'A' AND sale_year IN (1995, 2021, 2025)
    UNION ALL
    SELECT 'sector', sale_year, group_key, transaction_count, median_real_gbp
    FROM analytics.vw_annual_postcode_sector
    WHERE year_status = 'COMPLETE' AND population = 'A' AND sale_year IN (1995, 2021, 2025)
), endpoints AS (
    SELECT a.reporting_level, a.group_key, periods.start_year,
           MAX(a.transaction_count) FILTER (WHERE a.sale_year = periods.start_year) AS start_count,
           MAX(a.transaction_count) FILTER (WHERE a.sale_year = 2025) AS end_count,
           MAX(a.median_real_gbp) FILTER (WHERE a.sale_year = periods.start_year) AS start_real_gbp,
           MAX(a.median_real_gbp) FILTER (WHERE a.sale_year = 2025) AS end_real_gbp
    FROM annual AS a
    JOIN (VALUES (1995), (2021)) AS periods(start_year)
      ON a.sale_year IN (periods.start_year, 2025)
    GROUP BY a.reporting_level, a.group_key, periods.start_year
), calculated AS (
    SELECT e.*, end_real_gbp - start_real_gbp AS real_change_gbp,
           analytics.price_growth(end_real_gbp, start_real_gbp) AS real_growth_pct,
           COALESCE(group_key IS NOT NULL AND start_count >= 30 AND end_count >= 30
                    AND start_real_gbp > 0 AND end_real_gbp IS NOT NULL, FALSE) AS eligible
    FROM endpoints AS e
), ranks AS (
    SELECT c.*, CASE WHEN eligible THEN
               RANK() OVER (PARTITION BY reporting_level, start_year
                            ORDER BY CASE WHEN eligible THEN real_growth_pct END DESC NULLS LAST) END AS high_rank,
           CASE WHEN eligible THEN
               RANK() OVER (PARTITION BY reporting_level, start_year
                            ORDER BY CASE WHEN eligible THEN real_growth_pct END ASC NULLS LAST) END AS low_rank
    FROM calculated AS c
)
SELECT 'summary' AS row_kind, reporting_level, start_year, NULL::TEXT AS group_key,
       NULL::BIGINT AS start_count, NULL::BIGINT AS end_count, NULL::NUMERIC AS start_real_gbp,
       NULL::NUMERIC AS end_real_gbp, NULL::NUMERIC AS real_change_gbp, NULL::NUMERIC AS real_growth_pct,
       NULL::BIGINT AS high_rank, NULL::BIGINT AS low_rank,
       COUNT(*) FILTER (WHERE group_key IS NOT NULL) AS observed_keys,
       COUNT(*) FILTER (WHERE eligible) AS eligible_keys,
       COUNT(*) FILTER (WHERE eligible AND real_growth_pct < 0) AS declining_keys,
       COUNT(*) FILTER (WHERE group_key IS NOT NULL AND start_count IS NOT NULL AND end_count IS NOT NULL
                           AND (start_count < 30 OR end_count < 30)) AS low_volume_keys,
       COUNT(*) FILTER (WHERE group_key IS NOT NULL AND (start_count IS NULL OR end_count IS NULL))
           AS one_endpoint_keys
FROM ranks GROUP BY reporting_level, start_year
UNION ALL
SELECT 'group', reporting_level, start_year, group_key, start_count, end_count,
       start_real_gbp, end_real_gbp, real_change_gbp, real_growth_pct, high_rank, low_rank,
       NULL, NULL, NULL, NULL, NULL
FROM ranks
WHERE reporting_level = 'area' OR high_rank <= 10 OR low_rank <= 10
   OR group_key IN ('CF10', 'CF10 1') OR group_key IS NULL
ORDER BY 2, 3, 1 DESC, 11 NULLS LAST, 4 NULLS LAST;
