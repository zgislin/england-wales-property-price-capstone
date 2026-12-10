-- Apply as the local administrator in property_capstone_dev.
-- The cluster login dashboard_reader must already exist.
DO $$
BEGIN
    IF current_database() <> 'property_capstone_dev' THEN
        RAISE EXCEPTION 'Apply these grants only in property_capstone_dev';
    END IF;
END
$$;

REVOKE CONNECT, TEMPORARY ON DATABASE property_capstone_dev FROM PUBLIC;
REVOKE ALL ON SCHEMA public FROM PUBLIC;
REVOKE EXECUTE ON ALL FUNCTIONS IN SCHEMA analytics FROM PUBLIC;

GRANT CONNECT ON DATABASE property_capstone_dev TO dashboard_reader;
GRANT USAGE ON SCHEMA analytics, core TO dashboard_reader;
GRANT SELECT (source_file_id, sale_year, slot) ON analytics.approved_property_snapshot TO dashboard_reader;
GRANT SELECT (geography_source_file_id, cpih_source_file_id, reference_month)
    ON analytics.reference_release TO dashboard_reader;
GRANT SELECT (source_file_id, source_key, sha256, release_label) ON core.source_file TO dashboard_reader;
GRANT SELECT (source_file_id, month_start, index_value) ON core.dim_inflation TO dashboard_reader;
GRANT SELECT (sale_year, year_status, population, transaction_count,
    median_nominal_gbp, mean_nominal_gbp, median_real_gbp, mean_real_gbp)
    ON analytics.mv_annual_national TO dashboard_reader;
GRANT EXECUTE ON FUNCTION analytics.price_growth(numeric, numeric) TO dashboard_reader;

DO $$
BEGIN
    IF to_regprocedure('analytics.quarterly_region_sales(integer)') IS NOT NULL THEN
        GRANT EXECUTE ON FUNCTION analytics.quarterly_region_sales(integer) TO dashboard_reader;
    END IF;
    IF to_regprocedure('analytics.priciest_postcode(integer)') IS NOT NULL THEN
        GRANT EXECUTE ON FUNCTION analytics.priciest_postcode(integer) TO dashboard_reader;
    END IF;
    IF to_regprocedure('analytics.property_sales(text,text)') IS NOT NULL THEN
        GRANT EXECUTE ON FUNCTION analytics.property_sales(text, text) TO dashboard_reader;
    END IF;
    IF to_regclass('analytics.mv_postcode_annual') IS NOT NULL
       AND to_regclass('analytics.postcode_annual_release') IS NOT NULL THEN
        GRANT SELECT ON analytics.mv_postcode_annual, analytics.postcode_annual_release TO dashboard_reader;
    END IF;
END
$$;
