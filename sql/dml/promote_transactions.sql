-- Inputs: property_id, postcode_id and cpih_id are verified snapshot IDs.
-- Promote every source position once, preserving the original postcode for audit.
-- LEFT JOIN keeps missing/unmatched references instead of silently dropping sales.
-- Snapshot + postcode/month dimension keys ensure neither join multiplies rows.
WITH source_rows AS (
    SELECT p.*,
           LEFT(transfer_date, 10)::DATE AS sale_date,
           NULLIF(UPPER(REGEXP_REPLACE(postcode, '[[:space:]]+', '', 'g')), '') AS postcode_key
    FROM staging.price_paid AS p
    WHERE source_file_id = %(property_id)s
)
INSERT INTO core.fact_transactions (
    source_file_id, source_row_number, source_transaction_id, price_gbp, transfer_date,
    original_postcode, normalized_postcode, postcode_match_status, geography_source_file_id,
    inflation_source_file_id, property_type_code, old_new_code, tenure_code, ppd_category, record_status
)
SELECT p.source_file_id, p.source_row_number, p.transaction_id::UUID, p.price::BIGINT, p.sale_date,
       p.postcode, p.postcode_key,
       CASE WHEN p.postcode_key IS NULL THEN 'MISSING_POSTCODE'
            WHEN g.normalized_postcode IS NULL THEN 'UNMATCHED_POSTCODE'
            ELSE 'MATCHED' END,
       %(postcode_id)s, i.source_file_id, p.property_type, p.old_new, p.duration,
       p.ppd_category, p.record_status
FROM source_rows AS p
LEFT JOIN core.dim_geography AS g
       ON g.source_file_id = %(postcode_id)s AND g.normalized_postcode = p.postcode_key
LEFT JOIN core.dim_inflation AS i
       ON i.source_file_id = %(cpih_id)s
       AND i.month_start = p.sale_date - (EXTRACT(DAY FROM p.sale_date)::INTEGER - 1);
