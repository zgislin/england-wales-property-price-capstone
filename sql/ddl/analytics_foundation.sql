-- One approved file per year/slot selects a release without rewriting raw facts.
-- Slot 0 is a complete annual file; slots 1 and 2 form a split annual bundle.
CREATE TABLE IF NOT EXISTS analytics.approved_property_snapshot (
    source_file_id BIGINT PRIMARY KEY REFERENCES core.source_file (source_file_id),
    sale_year INTEGER NOT NULL CHECK (sale_year BETWEEN 1995 AND 2026),
    slot INTEGER NOT NULL CHECK (slot IN (0, 1, 2)),
    UNIQUE (sale_year, slot)
);

-- A TRUE-only primary key allows at most one shared reference policy.
-- Pin geography and March 2026 CPIH so all reporting uses the same context.
CREATE TABLE IF NOT EXISTS analytics.reference_release (
    singleton BOOLEAN PRIMARY KEY CHECK (singleton),
    geography_source_file_id BIGINT NOT NULL REFERENCES core.source_file (source_file_id),
    cpih_source_file_id BIGINT NOT NULL,
    reference_month DATE NOT NULL CHECK (reference_month = DATE '2026-03-01'),
    FOREIGN KEY (cpih_source_file_id, reference_month)
        REFERENCES core.dim_inflation (source_file_id, month_start)
);

-- Labels belong to a geography snapshot and code type; codes alone can overlap.
CREATE TABLE IF NOT EXISTS analytics.geography_name (
    geography_source_file_id BIGINT NOT NULL REFERENCES core.source_file (source_file_id),
    code_type TEXT NOT NULL CHECK (code_type IN ('CTRY', 'RGN')),
    code TEXT NOT NULL,
    display_name TEXT NOT NULL,
    lookup_source TEXT NOT NULL,
    PRIMARY KEY (geography_source_file_id, code_type, code)
);

-- Restate each sale in reference-month pounds before aggregating its real price.
-- STRICT preserves missing inputs as NULL; guarded division rejects bad indexes.
CREATE OR REPLACE FUNCTION analytics.real_price(
    nominal BIGINT, sale_index NUMERIC, reference_index NUMERIC
) RETURNS NUMERIC LANGUAGE SQL IMMUTABLE STRICT PARALLEL SAFE AS $$
    SELECT CASE WHEN sale_index > 0 AND reference_index > 0
                THEN nominal::NUMERIC * reference_index / NULLIF(sale_index, 0) END
$$;

-- Share one percentage definition across reports. NULLIF leaves a zero baseline
-- undefined instead of raising an error or inventing a growth rate.
CREATE OR REPLACE FUNCTION analytics.price_growth(
    current_price NUMERIC, previous_price NUMERIC
) RETURNS NUMERIC LANGUAGE SQL IMMUTABLE STRICT PARALLEL SAFE AS $$
    SELECT ROUND(100 * (current_price - previous_price) / NULLIF(previous_price, 0), 4)
$$;

-- Exclude incomplete split bundles so a half-loaded year is never a full year.
CREATE OR REPLACE VIEW analytics.vw_approved_property_sources AS
WITH complete_bundles AS (
    SELECT sale_year
    FROM analytics.approved_property_snapshot
    GROUP BY sale_year
    HAVING ARRAY_AGG(slot ORDER BY slot) IN (ARRAY[0], ARRAY[1, 2])
)
SELECT p.source_file_id, p.sale_year, p.slot,
       CASE WHEN p.sale_year <= 2025 THEN 'COMPLETE' ELSE 'PROVISIONAL' END AS year_status
FROM analytics.approved_property_snapshot AS p
JOIN complete_bundles USING (sale_year);

-- Preserve one row per approved source transaction while attaching references.
-- Unique dimension keys prevent join multiplication. LEFT JOIN retains sales
-- with unresolved geography/CPIH so quality reports and denominators stay honest.
CREATE OR REPLACE VIEW analytics.vw_property_transactions AS
SELECT f.source_transaction_id AS transaction_id,
       f.source_file_id, f.source_row_number, s.source_key, s.sha256 AS source_sha256,
       s.release_label AS property_release,
       f.transfer_date, approved.sale_year, approved.year_status, f.transaction_month,
       f.price_gbp AS nominal_price_gbp,
       i.index_value AS sale_cpih, r.index_value AS reference_cpih, policy.reference_month,
       analytics.real_price(f.price_gbp, i.index_value, r.index_value) AS real_price_gbp,
       f.property_type_code, t.property_type_name, f.ppd_category, f.record_status,
       f.original_postcode, f.normalized_postcode,
       SUBSTRING(postcode.outward FROM '^[A-Z]+') AS postcode_area,
       postcode.outward AS postcode_district,
       postcode.outward || ' ' || SUBSTRING(g.normalized_postcode FROM LENGTH(g.normalized_postcode) - 2 FOR 1)
           AS postcode_sector,
       -- Wales uses a placeholder region code; its country name supplies a label.
       g.region_code, COALESCE(region.display_name,
           CASE WHEN g.country_code = 'W92000004' AND g.region_code = 'W99999999'
                THEN country.display_name END) AS region_name,
       g.country_code, country.display_name AS country_name,
       f.postcode_match_status, f.geography_source_file_id, f.inflation_source_file_id
FROM core.fact_transactions AS f
JOIN analytics.vw_approved_property_sources AS approved ON approved.source_file_id = f.source_file_id
JOIN core.source_file AS s ON s.source_file_id = f.source_file_id
-- The singleton policy supplies one shared reference, not one policy per sale.
CROSS JOIN analytics.reference_release AS policy
JOIN core.dim_inflation AS r
  ON (r.source_file_id, r.month_start) = (policy.cpih_source_file_id, policy.reference_month)
LEFT JOIN core.dim_geography AS g
  ON (g.source_file_id, g.normalized_postcode) = (f.geography_source_file_id, f.matched_postcode)
 AND g.source_file_id = policy.geography_source_file_id
LEFT JOIN core.dim_inflation AS i
  ON (i.source_file_id, i.month_start) = (f.inflation_source_file_id, f.transaction_month)
 AND i.source_file_id = policy.cpih_source_file_id
LEFT JOIN core.dim_property_type AS t ON t.property_type_code = f.property_type_code
LEFT JOIN analytics.geography_name AS country
  ON (country.geography_source_file_id, country.code_type, country.code) =
     (g.source_file_id, 'CTRY', g.country_code)
LEFT JOIN analytics.geography_name AS region
  ON (region.geography_source_file_id, region.code_type, region.code) =
     (g.source_file_id, 'RGN', g.region_code)
-- Parse only recognised full postcodes; malformed matched keys remain unresolved
-- at area/district/sector level instead of creating invented reporting groups.
CROSS JOIN LATERAL (
    SELECT CASE WHEN g.normalized_postcode ~ '^(GIR0AA|[A-Z]{1,2}[0-9][A-Z0-9]?[0-9][A-Z]{2})$'
                THEN LEFT(g.normalized_postcode, -3) END AS outward
) AS postcode;
