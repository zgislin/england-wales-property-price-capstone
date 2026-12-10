CREATE OR REPLACE FUNCTION analytics.property_sales(postcode_key text, reporting_population text)
RETURNS TABLE (house text, unit text, street text, sale_date date, price_gbp bigint)
LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $$
    SELECT upper(btrim(s.paon)), coalesce(upper(btrim(s.saon)), ''),
           coalesce(upper(btrim(s.street)), ''), f.transfer_date, f.price_gbp
    FROM analytics.reference_release AS policy
    JOIN core.fact_transactions AS f
      ON f.geography_source_file_id = policy.geography_source_file_id
     AND f.matched_postcode = postcode_key
    JOIN analytics.vw_approved_property_sources AS approved USING (source_file_id)
    JOIN staging.price_paid AS s USING (source_file_id, source_row_number)
    WHERE postcode_key ~ '^(GIR0AA|[A-Z]{1,2}[0-9][A-Z0-9]?[0-9][A-Z]{2})$'
      AND approved.year_status = 'COMPLETE'
      AND f.transfer_date >= DATE '1995-01-01' AND f.transfer_date < DATE '2026-01-01'
      AND (reporting_population = 'ALL' OR (reporting_population = 'A' AND f.ppd_category = 'A'))
      AND f.price_gbp > 0
    ORDER BY f.transfer_date DESC, f.source_file_id, f.source_row_number
$$;

REVOKE ALL ON FUNCTION analytics.property_sales(text, text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION analytics.property_sales(text, text) TO dashboard_reader;
