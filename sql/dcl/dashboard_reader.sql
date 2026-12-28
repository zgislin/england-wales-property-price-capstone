-- Apply as the local administrator in property_capstone_dev.
-- The cluster login dashboard_reader must already exist.
-- Refuse a different database before changing its permissions.
DO $$
BEGIN
    IF current_database() <> 'property_capstone_dev' THEN
        RAISE EXCEPTION 'Apply these grants only in property_capstone_dev';
    END IF;
END
$$;

-- Replace broad defaults with explicit rights for the reporting login.
REVOKE CONNECT, TEMPORARY ON DATABASE property_capstone_dev FROM PUBLIC;
-- A shared public schema must not become an object-substitution entry point.
REVOKE ALL ON SCHEMA public FROM PUBLIC;
-- Owner-rights reporting functions need individual execution grants below.
REVOKE EXECUTE ON ALL FUNCTIONS IN SCHEMA analytics FROM PUBLIC;

-- Connection and schema visibility do not themselves allow table reads.
GRANT CONNECT ON DATABASE property_capstone_dev TO dashboard_reader;
-- core visibility supports only the specific reference columns granted below.
GRANT USAGE ON SCHEMA analytics, core TO dashboard_reader;
-- These columns let the app verify which immutable property snapshots are active.
GRANT SELECT (source_file_id, sale_year, slot) ON analytics.approved_property_snapshot TO dashboard_reader;
-- The release policy pins the geography and inflation reference used by reports.
GRANT SELECT (geography_source_file_id, cpih_source_file_id, reference_month)
    ON analytics.reference_release TO dashboard_reader;
-- File identity/checksum is enough to validate a release without raw source rows.
GRANT SELECT (source_file_id, source_key, sha256, release_label) ON core.source_file TO dashboard_reader;
-- Monthly reference values support inflation checks without any write rights.
GRANT SELECT (source_file_id, month_start, index_value) ON core.dim_inflation TO dashboard_reader;
-- Expose only national aggregate fields used by the read-only dashboard.
GRANT SELECT (sale_year, year_status, population, transaction_count,
    median_nominal_gbp, mean_nominal_gbp, median_real_gbp, mean_real_gbp)
    ON analytics.mv_annual_national TO dashboard_reader;
-- Use the same growth definition in SQL validation and dashboard calculations.
GRANT EXECUTE ON FUNCTION analytics.price_growth(numeric, numeric) TO dashboard_reader;

-- Optional reports may be installed later. Grant only objects already present so
-- base setup works too, then each installer can grant its own narrow read API.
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
    IF to_regprocedure('analytics.search_homes(text,text,text,text,text,text,integer,boolean)') IS NOT NULL THEN
        GRANT EXECUTE ON FUNCTION analytics.search_homes(text, text, text, text, text, text, integer, boolean)
            TO dashboard_reader;
    END IF;
    IF to_regclass('analytics.mv_postcode_annual') IS NOT NULL
       AND to_regclass('analytics.postcode_annual_release') IS NOT NULL THEN
        GRANT SELECT ON analytics.mv_postcode_annual, analytics.postcode_annual_release TO dashboard_reader;
    END IF;
    IF to_regprocedure('analytics.buyer_budget_summary(text,text,text,integer,integer,text,bigint)') IS NOT NULL THEN
        GRANT EXECUTE ON FUNCTION analytics.buyer_budget_summary(text, text, text, integer, integer, text, bigint)
            TO dashboard_reader;
    END IF;
    IF to_regprocedure('analytics.buyer_recent_comparables(text,text,text,text,text,integer,integer,integer)') IS NOT NULL THEN
        GRANT EXECUTE ON FUNCTION analytics.buyer_recent_comparables(text, text, text, text, text, integer, integer, integer)
            TO dashboard_reader;
    END IF;
    IF to_regprocedure('analytics.buyer_home_details(text,text,text,text,text)') IS NOT NULL THEN
        GRANT EXECUTE ON FUNCTION analytics.buyer_home_details(text, text, text, text, text) TO dashboard_reader;
    END IF;
    IF to_regclass('analytics.buyer_tools_release') IS NOT NULL THEN
        GRANT SELECT ON analytics.buyer_tools_release TO dashboard_reader;
    END IF;
END
$$;
