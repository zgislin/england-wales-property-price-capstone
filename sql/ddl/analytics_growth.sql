-- LAG finds the previous observed row; the explicit year/status checks below
-- ensure a gap or provisional year is not presented as annual complete growth.
CREATE OR REPLACE VIEW analytics.vw_annual_growth AS
WITH previous AS (
    SELECT prices.*,
           LAG(sale_year) OVER periods AS previous_year,
           LAG(year_status) OVER periods AS previous_status,
           LAG(transaction_count) OVER periods AS previous_count,
           LAG(median_nominal_gbp) OVER periods AS previous_nominal_gbp,
           LAG(median_real_gbp) OVER periods AS previous_real_gbp
    FROM analytics.vw_annual_prices AS prices
    WINDOW periods AS (
        PARTITION BY reporting_level, population, group_key, group_name ORDER BY sale_year
    )
)
SELECT *,
       CASE WHEN sale_year = previous_year + 1
                  AND year_status = 'COMPLETE' AND previous_status = 'COMPLETE'
            THEN analytics.price_growth(median_nominal_gbp, previous_nominal_gbp) END
           AS yoy_nominal_pct,
       CASE WHEN sale_year = previous_year + 1
                  AND year_status = 'COMPLETE' AND previous_status = 'COMPLETE'
            THEN analytics.price_growth(median_real_gbp, previous_real_gbp) END
           AS yoy_real_pct,
       CASE WHEN sale_year = previous_year + 1
                  AND year_status = 'COMPLETE' AND previous_status = 'COMPLETE'
            THEN low_volume OR previous_count < 30 END AS comparison_low_volume
FROM previous;

-- Require both complete endpoints for each level/population/group comparison.
-- Keep low-volume groups visible, but only named groups with >=30 sales at both
-- endpoints receive ranks. RANK keeps gaps after ties; DENSE_RANK does not.
CREATE OR REPLACE FUNCTION analytics.long_term_growth(
    start_year INTEGER, end_year INTEGER, requested_level TEXT, requested_population TEXT
) RETURNS TABLE (
    group_key TEXT, group_name TEXT, start_count BIGINT, end_count BIGINT,
    low_volume BOOLEAN, nominal_growth_pct NUMERIC, real_growth_pct NUMERIC,
    real_rank BIGINT, real_dense_rank BIGINT
) LANGUAGE SQL STABLE PARALLEL SAFE AS $$
    WITH endpoints AS (
        SELECT p.group_key, p.group_name,
               MAX(p.transaction_count) FILTER (WHERE p.sale_year = $1) AS start_count,
               MAX(p.transaction_count) FILTER (WHERE p.sale_year = $2) AS end_count,
               MAX(p.median_nominal_gbp) FILTER (WHERE p.sale_year = $1) AS start_nominal,
               MAX(p.median_nominal_gbp) FILTER (WHERE p.sale_year = $2) AS end_nominal,
               MAX(p.median_real_gbp) FILTER (WHERE p.sale_year = $1) AS start_real,
               MAX(p.median_real_gbp) FILTER (WHERE p.sale_year = $2) AS end_real
        FROM analytics.vw_annual_prices AS p
        WHERE $1 < $2 AND p.sale_year IN ($1, $2)
          AND p.year_status = 'COMPLETE'
          AND p.reporting_level = $3 AND p.population = $4
        GROUP BY p.group_key, p.group_name
        HAVING COUNT(*) = 2
    ), growth AS (
        SELECT e.*, e.start_count < 30 OR e.end_count < 30 AS low_volume,
               analytics.price_growth(e.end_nominal, e.start_nominal) AS nominal_pct,
               analytics.price_growth(e.end_real, e.start_real) AS real_pct
        FROM endpoints AS e
    ), scored AS (
        SELECT g.*, CASE WHEN g.group_key IS NOT NULL AND NOT g.low_volume
                         THEN g.real_pct END AS score
        FROM growth AS g
    )
    SELECT s.group_key, s.group_name, s.start_count, s.end_count, s.low_volume, s.nominal_pct, s.real_pct,
           CASE WHEN s.score IS NOT NULL THEN RANK() OVER ranked END,
           CASE WHEN s.score IS NOT NULL THEN DENSE_RANK() OVER ranked END
    FROM scored AS s
    WINDOW ranked AS (ORDER BY s.score DESC NULLS LAST)
$$;

-- Count quality gaps within the full selected population, including unresolved
-- sales. COUNT(*) gives the denominator; filtered counts describe each issue.
CREATE OR REPLACE VIEW analytics.vw_data_quality_annual AS
SELECT sale_year, year_status, ppd_category, COUNT(*) AS transaction_count,
       COUNT(*) FILTER (WHERE postcode_match_status = 'MISSING_POSTCODE') AS missing_postcode_count,
       COUNT(*) FILTER (WHERE postcode_match_status = 'UNMATCHED_POSTCODE') AS unmatched_postcode_count,
       COUNT(*) FILTER (WHERE country_code IS NULL) AS missing_country_count,
       COUNT(*) FILTER (WHERE region_name IS NULL) AS missing_region_name_count,
       COUNT(*) FILTER (WHERE postcode_match_status = 'MATCHED' AND postcode_district IS NULL)
           AS matched_without_standard_district_count,
       COUNT(*) FILTER (WHERE sale_cpih IS NULL OR sale_cpih <= 0) AS missing_or_invalid_cpih_count
FROM analytics.vw_property_transactions
GROUP BY sale_year, year_status, ppd_category;
