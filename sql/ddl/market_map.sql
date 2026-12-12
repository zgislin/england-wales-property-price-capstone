-- Read only a requested year's Category A sales, then rank full-postcode medians.
-- SECURITY DEFINER exposes this report without granting fact-table access. A
-- fixed safe search_path and qualified tables prevent object-name substitution.
CREATE OR REPLACE FUNCTION analytics.priciest_postcode(selected_year integer)
RETURNS TABLE (postcode text, median_gbp double precision, sales bigint)
LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $$
    -- Filter the large fact table before the ordered per-postcode aggregation.
    WITH selected AS MATERIALIZED (
        SELECT f.matched_postcode, f.price_gbp
        FROM analytics.reference_release AS policy
        JOIN core.fact_transactions AS f
          ON f.geography_source_file_id = policy.geography_source_file_id
        JOIN analytics.vw_approved_property_sources AS approved
          ON approved.source_file_id = f.source_file_id AND approved.sale_year = selected_year
        WHERE selected_year BETWEEN 1995 AND 2025
          AND f.transfer_date >= make_date(selected_year, 1, 1)
          AND f.transfer_date < make_date(selected_year + 1, 1, 1)
          AND f.matched_postcode IS NOT NULL AND f.ppd_category = 'A' AND f.price_gbp > 0
    )
    SELECT matched_postcode, percentile_cont(0.5) WITHIN GROUP (ORDER BY price_gbp), count(*)
    FROM selected
    GROUP BY matched_postcode
    -- A small postcode sample must not win a ranking on one expensive sale.
    HAVING count(*) >= 30
    ORDER BY 2 DESC, 1
    LIMIT 1
$$;

-- Override PostgreSQL's default public execution for owner-powered functions.
REVOKE ALL ON FUNCTION analytics.priciest_postcode(integer) FROM PUBLIC;
-- Grant the report only, rather than exposing its underlying transaction rows.
GRANT EXECUTE ON FUNCTION analytics.priciest_postcode(integer) TO dashboard_reader;

-- Return all quarters together so the UI can cache one year's counts in one read.
-- The same owner-rights/search_path rules keep this a narrow reporting surface.
CREATE OR REPLACE FUNCTION analytics.quarterly_region_sales(selected_year integer)
RETURNS TABLE (quarter integer, region text, sales bigint)
LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
SET work_mem = '64MB'
AS $$
    -- Date bounds retain index access and exclude transactions outside this year.
    WITH selected AS MATERIALIZED (
        SELECT f.transfer_date, f.geography_source_file_id, f.matched_postcode
        FROM core.fact_transactions AS f
        JOIN analytics.vw_approved_property_sources AS approved USING (source_file_id)
        JOIN analytics.reference_release AS policy
          ON policy.geography_source_file_id = f.geography_source_file_id
        WHERE selected_year BETWEEN 1995 AND 2025
          AND approved.sale_year = selected_year AND approved.year_status = 'COMPLETE'
          AND f.transfer_date >= make_date(selected_year, 1, 1)
          AND f.transfer_date < make_date(selected_year + 1, 1, 1)
          AND f.ppd_category = 'A' AND f.matched_postcode IS NOT NULL
    -- Count first: join one row per quarter/postcode to geography instead of
    -- repeating label joins for every sale. SUM restores regional sale counts.
    ), postcode_counts AS (
        SELECT extract(quarter FROM transfer_date)::integer AS quarter,
               geography_source_file_id, matched_postcode, count(*) AS sales
        FROM selected
        GROUP BY 1, 2, 3
    )
    SELECT p.quarter, coalesce(r.display_name, w.display_name), sum(p.sales)::bigint
    FROM postcode_counts AS p
    JOIN core.dim_geography AS g
      ON (g.source_file_id, g.normalized_postcode) = (p.geography_source_file_id, p.matched_postcode)
    LEFT JOIN analytics.geography_name AS r
      ON (r.geography_source_file_id, r.code_type, r.code) = (g.source_file_id, 'RGN', g.region_code)
    -- Wales has no ordinary English region label, so use its country label.
    LEFT JOIN analytics.geography_name AS w
      ON (w.geography_source_file_id, w.code_type, w.code) = (g.source_file_id, 'CTRY', 'W92000004')
     AND g.country_code = 'W92000004' AND g.region_code = 'W99999999'
    WHERE coalesce(r.display_name, w.display_name) IS NOT NULL
    GROUP BY 1, 2
    ORDER BY 1, 3 DESC, 2
$$;

-- Keep privileged execution restricted even though the function only reads.
REVOKE ALL ON FUNCTION analytics.quarterly_region_sales(integer) FROM PUBLIC;
-- Callers receive aggregate counts without direct access to core fact rows.
GRANT EXECUTE ON FUNCTION analytics.quarterly_region_sales(integer) TO dashboard_reader;
