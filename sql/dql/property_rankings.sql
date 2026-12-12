-- Maintenance creates only session-local tables; permanent source tables are read.
-- Sort/hash work can spill to disk under the CLI's explicit memory/disk limits.
-- SESSION SOURCE CACHE
CREATE TEMP TABLE property_ranking_sales ON COMMIT DROP AS
SELECT f.matched_postcode COLLATE "C" AS postcode,
           s.paon AS house, s.saon AS unit, s.street,
           f.transfer_date AS sale_date, f.price_gbp, f.property_type_code, f.ppd_category
    FROM core.fact_transactions AS f
    JOIN staging.price_paid AS s USING (source_file_id, source_row_number)
    WHERE f.geography_source_file_id = (SELECT geography_source_file_id FROM analytics.reference_release)
      -- An array of only the 37 approved file IDs is bounded, unlike per-home
      -- sale arrays. This membership check avoids multiplying facts across snapshots.
      AND f.source_file_id = ANY(ARRAY(
          SELECT source_file_id FROM analytics.vw_approved_property_sources WHERE year_status = 'COMPLETE'
      ))
      AND f.transfer_date >= DATE '1995-01-01' AND f.transfer_date < DATE '2026-01-01'
      AND f.property_type_code IN ('D', 'S', 'T', 'F') AND f.price_gbp > 0
      AND f.matched_postcode ~ '^(GIR0AA|[A-Z]{1,2}[0-9][A-Z0-9]?[0-9][A-Z]{2})$'
      AND coalesce(btrim(s.paon), '') <> ''
    -- Store neighbouring postcodes together, avoiding random heap reads later.
    ORDER BY f.matched_postcode COLLATE "C";

-- PARTITION QUERY
-- Build one postcode-area partition. Each home and full postcode belongs to one
-- area, so its local top ten is sufficient when Python merges the global ten.
-- Keep the address join in maintenance; the dashboard reads only the JSON cache.
WITH source_sales AS MATERIALIZED (
    -- BEGIN SOURCE QUERY (the SQL fixture replaces only this source boundary)
    SELECT * FROM pg_temp.property_ranking_sales
    WHERE postcode >= %(lower)s AND postcode < %(upper)s
    -- END SOURCE QUERY
), eligible AS MATERIALIZED (
    SELECT population, postcode,
           upper(btrim(house)) AS house, coalesce(upper(btrim(unit)), '') AS unit,
           coalesce(upper(btrim(street)), '') AS street, sale_date, price_gbp
    FROM source_sales
    CROSS JOIN (VALUES ('A'), ('ALL')) AS populations(population)
    WHERE postcode ~ '^(GIR0AA|[A-Z]{1,2}[0-9][A-Z0-9]?[0-9][A-Z]{2})$'
      AND coalesce(btrim(house), '') <> ''
      AND sale_date >= DATE '1995-01-01' AND sale_date < DATE '2026-01-01'
      AND property_type_code IN ('D', 'S', 'T', 'F') AND price_gbp > 0
      AND (population = 'ALL' OR ppd_category = 'A')
), home_totals AS MATERIALIZED (
    -- Count official source records, not distinct dates/prices or UUIDs.
    SELECT population, postcode, house, unit, street, count(*) AS sale_count,
           min(sale_date) AS first_sale_date, max(sale_date) AS last_sale_date,
           max(price_gbp) AS price_gbp
    FROM eligible GROUP BY population, postcode, house, unit, street
), homes AS MATERIALIZED (
    -- MIN/MAX endpoints use constant-size state instead of arrays of every sale.
    -- Conflicting prices on the earliest/latest date make that endpoint ambiguous;
    -- those homes remain in other rankings but are excluded from the gain list.
    SELECT t.population, t.postcode, t.house, t.unit, t.street, t.sale_count,
           t.first_sale_date, t.last_sale_date, t.price_gbp,
           min(e.price_gbp) FILTER (WHERE e.sale_date = t.first_sale_date) AS first_price_gbp,
           max(e.price_gbp) FILTER (WHERE e.sale_date = t.first_sale_date) AS first_price_max,
           min(e.price_gbp) FILTER (WHERE e.sale_date = t.last_sale_date) AS last_price_gbp,
           max(e.price_gbp) FILTER (WHERE e.sale_date = t.last_sale_date) AS last_price_max,
           min(e.sale_date) FILTER (WHERE e.price_gbp = t.price_gbp) AS sale_date
    FROM home_totals AS t JOIN eligible AS e
      USING (population, postcode, house, unit, street)
    GROUP BY t.population, t.postcode, t.house, t.unit, t.street, t.sale_count,
             t.first_sale_date, t.last_sale_date, t.price_gbp
), increases AS MATERIALIZED (
    SELECT population, postcode, house, unit, street, first_sale_date, first_price_gbp,
           last_sale_date, last_price_gbp,
           last_price_gbp - first_price_gbp AS price_increase_gbp,
           round(100::numeric * (last_price_gbp - first_price_gbp) / first_price_gbp, 4)
             AS price_increase_pct
    FROM homes
    WHERE last_sale_date > first_sale_date AND last_price_gbp > first_price_gbp
      AND first_price_gbp = first_price_max AND last_price_gbp = last_price_max
), postcodes AS MATERIALIZED (
    -- This denominator matches the homes lists, including the known-house rule.
    SELECT population, postcode, sum(sale_count)::bigint AS sale_count
    FROM homes GROUP BY population, postcode
)
SELECT p.population,
       coalesce((SELECT jsonb_agg(to_jsonb(r)) FROM (
           SELECT postcode, house, unit, street, sale_count FROM homes
           WHERE population = p.population
           ORDER BY sale_count DESC, postcode COLLATE "C", house COLLATE "C", unit COLLATE "C", street COLLATE "C" LIMIT 10
       ) r), '[]'::jsonb) AS most_traded_homes,
       coalesce((SELECT jsonb_agg(to_jsonb(r)) FROM (
           SELECT postcode, sale_count FROM postcodes WHERE population = p.population
           ORDER BY sale_count DESC, postcode COLLATE "C" LIMIT 10
       ) r), '[]'::jsonb) AS busiest_full_postcodes,
       coalesce((SELECT jsonb_agg(to_jsonb(r) - 'population') FROM (
           SELECT * FROM increases WHERE population = p.population
           ORDER BY price_increase_gbp DESC, postcode COLLATE "C", house COLLATE "C", unit COLLATE "C", street COLLATE "C" LIMIT 10
       ) r), '[]'::jsonb) AS largest_price_increases,
       coalesce((SELECT jsonb_agg(to_jsonb(r)) FROM (
           SELECT postcode, house, unit, street, sale_date, price_gbp FROM homes
           WHERE population = p.population
           ORDER BY price_gbp DESC, postcode COLLATE "C", house COLLATE "C", unit COLLATE "C", street COLLATE "C" LIMIT 10
       ) r), '[]'::jsonb) AS most_expensive_homes,
       jsonb_build_object(
           'eligible_sale_count', (SELECT coalesce(sum(sale_count), 0) FROM homes WHERE population = p.population),
           'home_count', (SELECT count(*) FROM homes WHERE population = p.population),
           'full_postcode_count', (SELECT count(*) FROM postcodes WHERE population = p.population),
           'positive_increase_home_count', (SELECT count(*) FROM increases WHERE population = p.population)
       ) AS statistics
FROM (VALUES ('A'), ('ALL')) AS p(population)
ORDER BY p.population;
