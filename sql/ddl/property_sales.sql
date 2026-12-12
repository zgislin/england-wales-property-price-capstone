-- A full-postcode lookup exposes sale fields without granting raw address-table
-- access. SECURITY DEFINER runs with the owner's rights, so object names are
-- schema-qualified and search_path places pg_catalog before the temporary schema.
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
    -- Source position restores exactly this sale's address, not a UUID revision.
    JOIN staging.price_paid AS s USING (source_file_id, source_row_number)
    WHERE postcode_key ~ '^(GIR0AA|[A-Z]{1,2}[0-9][A-Z0-9]?[0-9][A-Z]{2})$'
      AND approved.year_status = 'COMPLETE'
      AND f.transfer_date >= DATE '1995-01-01' AND f.transfer_date < DATE '2026-01-01'
      AND (reporting_population = 'ALL' OR (reporting_population = 'A' AND f.ppd_category = 'A'))
      AND f.price_gbp > 0
    ORDER BY f.transfer_date DESC, f.source_file_id, f.source_row_number
$$;

-- PostgreSQL otherwise grants new functions to PUBLIC by default.
REVOKE ALL ON FUNCTION analytics.property_sales(text, text) FROM PUBLIC;
-- The dashboard receives only this bounded entry point, not staging SELECT.
GRANT EXECUTE ON FUNCTION analytics.property_sales(text, text) TO dashboard_reader;

-- Visit indexed postcode keys in order, then resolve only each postcode's homes.
-- Stop after one bounded page; never sort all transactions for a partial prefix.
-- The default 51 rows supplies 50 homes plus one next-page indicator.
-- SECURITY DEFINER needs the same restricted search_path as the history lookup.
CREATE OR REPLACE FUNCTION analytics.search_homes(
    query_key text, reporting_population text,
    after_postcode text DEFAULT NULL, after_house text DEFAULT '',
    after_unit text DEFAULT '', after_street text DEFAULT '',
    result_limit integer DEFAULT 51, exact_district boolean DEFAULT FALSE
)
RETURNS TABLE (postcode text, house text, unit text, street text)
LANGUAGE plpgsql STABLE SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $$
DECLARE
    v_source bigint;
    v_postcode text;
    v_address record;
    v_count integer := 0;
    v_limit integer := greatest(1, least(coalesce(result_limit, 51), 101));
    v_full boolean;
    v_upper text;
BEGIN
    -- Require a digit: LS is too broad, while literal LS1 includes LS10 to LS19.
    IF query_key IS NULL
       OR query_key !~ '^(GIR0A{0,2}|[A-Z]{1,2}[0-9][A-Z0-9]?([0-9][A-Z]{0,2})?)$'
       OR reporting_population IS NULL OR reporting_population NOT IN ('A', 'ALL') THEN
        RETURN;
    END IF;
    v_full := query_key ~ '^(GIR0AA|[A-Z]{1,2}[0-9][A-Z0-9]?[0-9][A-Z]{2})$';
    -- A half-open text range uses the postcode index without a wildcard scan.
    v_upper := left(query_key, length(query_key) - 1)
               || chr(ascii(right(query_key, 1)) + 1);
    -- Keep address discovery on the same geography snapshot as the release.
    SELECT policy.geography_source_file_id INTO v_source
    FROM analytics.reference_release AS policy;

    FOR v_postcode IN
        SELECT g.normalized_postcode
        FROM core.dim_geography AS g
        WHERE g.source_file_id = v_source
          AND g.normalized_postcode >= query_key AND g.normalized_postcode < v_upper
          AND (after_postcode IS NULL OR g.normalized_postcode >= after_postcode)
          AND g.normalized_postcode ~ '^(GIR0AA|[A-Z]{1,2}[0-9][A-Z0-9]?[0-9][A-Z]{2})$'
          AND ((v_full AND g.normalized_postcode = query_key)
               OR (NOT v_full AND (NOT coalesce(exact_district, FALSE)
                                   OR length(g.normalized_postcode) = length(query_key) + 3)))
        ORDER BY g.normalized_postcode
    LOOP
        FOR v_address IN
            SELECT DISTINCT address.house, address.unit, address.street
            FROM LATERAL (
                SELECT f.source_file_id, f.source_row_number
                FROM core.fact_transactions AS f
                WHERE f.geography_source_file_id = v_source AND f.matched_postcode = v_postcode
                  AND f.transfer_date >= DATE '1995-01-01' AND f.transfer_date < DATE '2026-01-01'
                  AND (reporting_population = 'ALL' OR f.ppd_category = 'A') AND f.price_gbp > 0
                -- Preserve this per-postcode boundary before resolving addresses.
                -- This OFFSET is a planner fence, not page-number pagination.
                OFFSET 0
            ) AS matched
            JOIN analytics.vw_approved_property_sources AS approved USING (source_file_id)
            JOIN staging.price_paid AS s USING (source_file_id, source_row_number)
            -- Blank optional units/streets share one sortable identity. House
            -- must be present, and unit stays in the key so flats do not merge.
            CROSS JOIN LATERAL (
                SELECT coalesce(upper(btrim(s.paon)), '') AS house,
                       coalesce(upper(btrim(s.saon)), '') AS unit,
                       coalesce(upper(btrim(s.street)), '') AS street
            ) AS address
            WHERE approved.year_status = 'COMPLETE' AND address.house <> ''
              -- Resume strictly after the last full address key, without OFFSET.
              AND (after_postcode IS NULL OR
                   (v_postcode, address.house, address.unit, address.street) >
                   (after_postcode, coalesce(after_house, ''), coalesce(after_unit, ''), coalesce(after_street, '')))
            ORDER BY address.house, address.unit, address.street
            -- Stop inside this postcode once the total page budget is exhausted.
            LIMIT v_limit - v_count
        LOOP
            postcode := v_postcode;
            house := v_address.house;
            unit := v_address.unit;
            street := v_address.street;
            RETURN NEXT;
            v_count := v_count + 1;
            IF v_count >= v_limit THEN
                RETURN;
            END IF;
        END LOOP;
    END LOOP;
END
$$;

-- Remove default public execution before granting the dashboard's narrow API.
REVOKE ALL ON FUNCTION analytics.search_homes(text, text, text, text, text, text, integer, boolean) FROM PUBLIC;
-- The owner can read addresses, but callers still cannot read raw staging rows.
GRANT EXECUTE ON FUNCTION analytics.search_homes(text, text, text, text, text, text, integer, boolean) TO dashboard_reader;
