-- Interpolate exact integer-pound observations with NUMERIC arithmetic. One
-- bounded postcode scope supplies the sorted array; no nationwide array is built.
CREATE OR REPLACE FUNCTION analytics.buyer_percentile(prices bigint[], fraction numeric)
RETURNS numeric LANGUAGE sql IMMUTABLE STRICT PARALLEL SAFE AS $$
    WITH position AS (
        SELECT 1 + (cardinality(prices) - 1) * fraction AS value
        WHERE cardinality(prices) > 0 AND fraction BETWEEN 0 AND 1
    )
    SELECT prices[floor(value)::integer]::numeric
           + (prices[ceil(value)::integer]::numeric - prices[floor(value)::integer])
             * (value - floor(value))
    FROM position
$$;
REVOKE ALL ON FUNCTION analytics.buyer_percentile(bigint[], numeric) FROM PUBLIC;

-- Only a local postcode scope is accepted. Values are checked inside SQL as
-- well as Python so direct reader calls cannot request a whole-country scan.
CREATE OR REPLACE FUNCTION analytics.buyer_budget_summary(
    scope_level text, location_key text, reporting_population text,
    first_year integer, last_year integer, selected_type text, budget_gbp bigint
)
RETURNS TABLE (
    count bigint, within_budget_count bigint, within_budget_pct numeric,
    q1_gbp numeric, median_gbp numeric, q3_gbp numeric,
    min_gbp bigint, max_gbp bigint, first_sale_date date, last_sale_date date,
    comparisons jsonb, by_year jsonb
)
LANGUAGE plpgsql STABLE SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $$
DECLARE
    upper_key text;
    postcode_length integer;
BEGIN
    IF scope_level IS NULL OR location_key IS NULL
       OR reporting_population IS NULL OR reporting_population NOT IN ('A', 'ALL')
       OR first_year IS NULL OR last_year IS NULL
       OR first_year < 1995 OR last_year > 2025 OR first_year > last_year
       OR selected_type IS NULL OR selected_type NOT IN ('ALL', 'D', 'S', 'T', 'F')
       OR budget_gbp IS NULL OR budget_gbp < 0 OR budget_gbp > 1000000000000 THEN
        RAISE EXCEPTION 'Invalid budget explorer selection' USING ERRCODE = '22023';
    END IF;
    IF scope_level = 'district' AND location_key ~ '^(GIR|[A-Z]{1,2}[0-9][A-Z0-9]?)$' THEN
        postcode_length := length(location_key) + 3;
    ELSIF scope_level = 'sector' AND location_key ~ '^(GIR0|[A-Z]{1,2}[0-9][A-Z0-9]?[0-9])$' THEN
        postcode_length := length(location_key) + 2;
    ELSIF scope_level = 'postcode' AND location_key ~ '^(GIR0AA|[A-Z]{1,2}[0-9][A-Z0-9]?[0-9][A-Z]{2})$' THEN
        postcode_length := length(location_key);
    ELSE
        RAISE EXCEPTION 'Invalid postcode scope' USING ERRCODE = '22023';
    END IF;
    upper_key := left(location_key, -1) || chr(ascii(right(location_key, 1)) + 1);

    RETURN QUERY
    WITH eligible AS MATERIALIZED (
        -- BEGIN BUDGET SOURCE
        SELECT f.price_gbp, f.transfer_date AS sale_date,
               f.old_new_code, f.tenure_code
        FROM core.fact_transactions AS f
        WHERE f.geography_source_file_id = (SELECT geography_source_file_id FROM analytics.reference_release)
          AND f.matched_postcode >= location_key AND f.matched_postcode < upper_key
          -- Length distinguishes district LS1 from districts LS10 through LS19.
          AND length(f.matched_postcode) = postcode_length
          AND f.matched_postcode ~ '^(GIR0AA|[A-Z]{1,2}[0-9][A-Z0-9]?[0-9][A-Z]{2})$'
          AND f.source_file_id = ANY(ARRAY(
              SELECT source_file_id FROM analytics.vw_approved_property_sources WHERE year_status = 'COMPLETE'
          ))
          AND f.transfer_date >= make_date(first_year, 1, 1)
          AND f.transfer_date < make_date(last_year + 1, 1, 1)
          AND f.price_gbp > 0 AND f.property_type_code IN ('D', 'S', 'T', 'F')
          AND (selected_type = 'ALL' OR f.property_type_code = selected_type)
          AND (reporting_population = 'ALL' OR f.ppd_category = 'A')
        -- END BUDGET SOURCE
    ), total AS (
        SELECT count(*) AS sales, count(*) FILTER (WHERE price_gbp <= budget_gbp) AS affordable,
               array_agg(price_gbp ORDER BY price_gbp) AS prices,
               min(price_gbp) AS minimum, max(price_gbp) AS maximum,
               min(sale_date) AS first_date, max(sale_date) AS last_date
        FROM eligible
    ), grouped AS (
        SELECT dimension, group_key, count(*) AS sales,
               count(*) FILTER (WHERE price_gbp <= budget_gbp) AS affordable,
               array_agg(price_gbp ORDER BY price_gbp) AS prices
        FROM eligible
        CROSS JOIN LATERAL (VALUES
            ('new_build', CASE WHEN old_new_code IN ('Y', 'N') THEN old_new_code ELSE 'UNKNOWN' END),
            ('tenure', CASE WHEN tenure_code IN ('F', 'L') THEN tenure_code ELSE 'UNKNOWN' END)
        ) AS groups(dimension, group_key)
        GROUP BY dimension, group_key
    ), annual AS (
        SELECT extract(year FROM sale_date)::integer AS sale_year, count(*) AS sales,
               count(*) FILTER (WHERE price_gbp <= budget_gbp) AS affordable,
               array_agg(price_gbp ORDER BY price_gbp) AS prices
        FROM eligible GROUP BY 1
    )
    SELECT t.sales, t.affordable, 100::numeric * t.affordable / nullif(t.sales, 0),
           analytics.buyer_percentile(t.prices, 0.25), analytics.buyer_percentile(t.prices, 0.5),
           analytics.buyer_percentile(t.prices, 0.75),
           t.minimum, t.maximum, t.first_date, t.last_date,
           coalesce((SELECT jsonb_agg(jsonb_build_object(
               'dimension', g.dimension, 'group_key', g.group_key, 'count', g.sales,
               'within_budget_count', g.affordable, 'median_gbp', analytics.buyer_percentile(g.prices, 0.5)
           ) ORDER BY g.dimension, g.group_key) FROM grouped AS g), '[]'::jsonb),
           coalesce((SELECT jsonb_agg(jsonb_build_object(
               'sale_year', a.sale_year, 'count', a.sales, 'within_budget_count', a.affordable,
               'median_gbp', analytics.buyer_percentile(a.prices, 0.5)
           ) ORDER BY a.sale_year) FROM annual AS a), '[]'::jsonb)
    FROM total AS t;
END
$$;

-- Resolve the chosen home before comparing it with other addresses. The latest
-- recorded type must be unambiguous; a previous house type is not substituted.
CREATE OR REPLACE FUNCTION analytics.buyer_recent_comparables(
    postcode_key text, subject_house text, subject_unit text, subject_street text,
    reporting_population text, first_year integer, last_year integer, result_limit integer
)
RETURNS TABLE (subject_type text, candidate_count bigint, rows jsonb)
LANGUAGE plpgsql STABLE SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $$
DECLARE
    district_key text;
    upper_key text;
    selected_type text;
BEGIN
    IF postcode_key IS NULL OR postcode_key !~ '^(GIR0AA|[A-Z]{1,2}[0-9][A-Z0-9]?[0-9][A-Z]{2})$'
       OR coalesce(btrim(subject_house), '') = ''
       OR reporting_population IS NULL OR reporting_population NOT IN ('A', 'ALL')
       OR first_year IS NULL OR last_year IS NULL OR first_year < 1995 OR last_year > 2025
       OR first_year > last_year OR last_year - first_year >= 10
       OR result_limit IS NULL OR result_limit NOT BETWEEN 1 AND 50 THEN
        RAISE EXCEPTION 'Invalid comparable-sales selection' USING ERRCODE = '22023';
    END IF;
    district_key := left(postcode_key, -3);
    upper_key := left(district_key, -1) || chr(ascii(right(district_key, 1)) + 1);

    WITH subject_sales AS MATERIALIZED (
        -- BEGIN SUBJECT SOURCE
        SELECT f.transfer_date AS sale_date, f.property_type_code
        FROM core.fact_transactions AS f
        JOIN staging.price_paid AS s USING (source_file_id, source_row_number)
        WHERE f.geography_source_file_id = (SELECT geography_source_file_id FROM analytics.reference_release)
          AND f.matched_postcode = postcode_key
          AND f.source_file_id = ANY(ARRAY(
              SELECT source_file_id FROM analytics.vw_approved_property_sources WHERE year_status = 'COMPLETE'
          ))
          AND f.transfer_date >= DATE '1995-01-01' AND f.transfer_date < make_date(last_year + 1, 1, 1)
          AND f.price_gbp > 0
          AND (reporting_population = 'ALL' OR f.ppd_category = 'A')
          AND (upper(btrim(s.paon)), coalesce(upper(btrim(s.saon)), ''), coalesce(upper(btrim(s.street)), ''))
              = (upper(btrim(subject_house)), upper(btrim(coalesce(subject_unit, ''))), upper(btrim(coalesce(subject_street, ''))))
        -- END SUBJECT SOURCE
    )
    SELECT CASE WHEN count(DISTINCT property_type_code) = 1 THEN min(property_type_code) END
    INTO selected_type
    FROM subject_sales WHERE sale_date = (SELECT max(sale_date) FROM subject_sales);

    IF selected_type IS NULL OR selected_type NOT IN ('D', 'S', 'T', 'F') THEN
        RETURN QUERY SELECT NULL::text, 0::bigint, '[]'::jsonb;
        RETURN;
    END IF;

    RETURN QUERY
    WITH matched_facts AS MATERIALIZED (
        -- BEGIN COMPARABLE FACTS
        SELECT f.source_file_id, f.source_row_number, f.matched_postcode AS postcode,
               f.transfer_date AS sale_date, f.price_gbp
        FROM core.fact_transactions AS f
        WHERE f.geography_source_file_id = (SELECT geography_source_file_id FROM analytics.reference_release)
          AND f.matched_postcode >= district_key AND f.matched_postcode < upper_key
          AND length(f.matched_postcode) = length(postcode_key)
          AND f.matched_postcode ~ '^(GIR0AA|[A-Z]{1,2}[0-9][A-Z0-9]?[0-9][A-Z]{2})$'
          AND f.source_file_id = ANY(ARRAY(
              SELECT source_file_id FROM analytics.vw_approved_property_sources WHERE year_status = 'COMPLETE'
          ))
          AND f.transfer_date >= make_date(first_year, 1, 1)
          AND f.transfer_date < make_date(last_year + 1, 1, 1)
          AND f.price_gbp > 0 AND f.property_type_code = selected_type
          AND (reporting_population = 'ALL' OR f.ppd_category = 'A')
        -- END COMPARABLE FACTS
    ), addresses AS MATERIALIZED (
        SELECT f.postcode, upper(btrim(s.paon)) AS house,
               coalesce(upper(btrim(s.saon)), '') AS unit,
               coalesce(upper(btrim(s.street)), '') AS street,
               f.sale_date, f.price_gbp
        FROM matched_facts AS f
        JOIN staging.price_paid AS s USING (source_file_id, source_row_number)
        WHERE coalesce(btrim(s.paon), '') <> ''
    ), other_homes AS (
        SELECT a.*, max(a.sale_date) OVER (PARTITION BY a.postcode, a.house, a.unit, a.street) AS latest_date
        FROM addresses AS a
        WHERE (a.postcode, a.house, a.unit, a.street) <>
              (postcode_key, upper(btrim(subject_house)), upper(btrim(coalesce(subject_unit, ''))), upper(btrim(coalesce(subject_street, ''))))
    ), latest AS MATERIALIZED (
        -- Repeated identical deeds still supply one comparable home. Conflicting
        -- prices on its latest day do not provide an unambiguous comparison.
        SELECT a.postcode, a.house, a.unit, a.street, a.sale_date, min(a.price_gbp) AS price_gbp
        FROM other_homes AS a WHERE a.sale_date = a.latest_date
        GROUP BY a.postcode, a.house, a.unit, a.street, a.sale_date
        HAVING min(a.price_gbp) = max(a.price_gbp)
    ), limited AS (
        SELECT l.*, selected_type AS property_type,
               CASE WHEN l.postcode = postcode_key THEN 'Same full postcode'
                    ELSE 'Same postcode district' END AS match_scope
        FROM latest AS l
        ORDER BY l.sale_date DESC, (l.postcode = postcode_key) DESC,
                 l.postcode COLLATE "C", l.house COLLATE "C", l.unit COLLATE "C", l.street COLLATE "C"
        LIMIT result_limit
    )
    SELECT selected_type, (SELECT count(*) FROM latest),
           coalesce((SELECT jsonb_agg(to_jsonb(l) ORDER BY l.sale_date DESC,
               (l.postcode = postcode_key) DESC, l.postcode COLLATE "C", l.house COLLATE "C",
               l.unit COLLATE "C", l.street COLLATE "C") FROM limited AS l), '[]'::jsonb);
END
$$;

-- Return only one selected home's history and its approved reference context.
-- LEFT JOIN on sale-month CPIH preserves a missing real price as NULL.
CREATE OR REPLACE FUNCTION analytics.buyer_home_details(
    postcode_key text, subject_house text, subject_unit text, subject_street text, reporting_population text
)
RETURNS TABLE (
    postcode text, house text, unit text, street text, sale_date date,
    price_gbp bigint, real_price_gbp numeric, property_type_code text,
    old_new_code text, tenure_code text, local_authority_code text, region_code text
)
LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $$
    SELECT f.matched_postcode, upper(btrim(s.paon)), coalesce(upper(btrim(s.saon)), ''),
           coalesce(upper(btrim(s.street)), ''), f.transfer_date, f.price_gbp,
           analytics.real_price(f.price_gbp, i.index_value, r.index_value),
           f.property_type_code, f.old_new_code, f.tenure_code, g.local_authority_code, g.region_code
    FROM core.fact_transactions AS f
    JOIN staging.price_paid AS s USING (source_file_id, source_row_number)
    CROSS JOIN analytics.reference_release AS policy
    JOIN core.dim_geography AS g
      ON (g.source_file_id, g.normalized_postcode) = (policy.geography_source_file_id, f.matched_postcode)
    JOIN core.dim_inflation AS r
      ON (r.source_file_id, r.month_start) = (policy.cpih_source_file_id, policy.reference_month)
    LEFT JOIN core.dim_inflation AS i
      ON (i.source_file_id, i.month_start) = (f.inflation_source_file_id, f.transaction_month)
     AND i.source_file_id = policy.cpih_source_file_id
    WHERE postcode_key ~ '^(GIR0AA|[A-Z]{1,2}[0-9][A-Z0-9]?[0-9][A-Z]{2})$'
      AND f.geography_source_file_id = policy.geography_source_file_id
      AND f.matched_postcode = postcode_key
      AND f.source_file_id = ANY(ARRAY(
          SELECT source_file_id FROM analytics.vw_approved_property_sources WHERE year_status = 'COMPLETE'
      ))
      AND f.transfer_date >= DATE '1995-01-01' AND f.transfer_date < DATE '2026-01-01'
      AND f.price_gbp > 0 AND f.property_type_code IN ('D', 'S', 'T', 'F')
      AND (reporting_population = 'ALL' OR (reporting_population = 'A' AND f.ppd_category = 'A'))
      AND (upper(btrim(s.paon)), coalesce(upper(btrim(s.saon)), ''), coalesce(upper(btrim(s.street)), ''))
          = (upper(btrim(subject_house)), upper(btrim(coalesce(subject_unit, ''))), upper(btrim(coalesce(subject_street, ''))))
    ORDER BY f.transfer_date DESC, f.source_file_id, f.source_row_number
$$;

-- New functions otherwise receive PUBLIC execution. Grant only these small APIs.
REVOKE ALL ON FUNCTION analytics.buyer_budget_summary(text, text, text, integer, integer, text, bigint) FROM PUBLIC;
REVOKE ALL ON FUNCTION analytics.buyer_recent_comparables(text, text, text, text, text, integer, integer, integer) FROM PUBLIC;
REVOKE ALL ON FUNCTION analytics.buyer_home_details(text, text, text, text, text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION analytics.buyer_budget_summary(text, text, text, integer, integer, text, bigint) TO dashboard_reader;
GRANT EXECUTE ON FUNCTION analytics.buyer_recent_comparables(text, text, text, text, text, integer, integer, integer) TO dashboard_reader;
GRANT EXECUTE ON FUNCTION analytics.buyer_home_details(text, text, text, text, text) TO dashboard_reader;
