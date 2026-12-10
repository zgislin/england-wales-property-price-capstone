-- Run only inside the setup command's rollback-only savepoint.
-- Explicit negative identity values keep the real identity sequence untouched.
DO $validation$
DECLARE
    adjusted_price NUMERIC;
    synthetic_count INTEGER;
BEGIN
    INSERT INTO core.source_file
        (source_file_id, dataset, source_key, source_url, sha256, size_bytes, downloaded_at)
    OVERRIDING SYSTEM VALUE
    VALUES
        (-1, 'PRICE_PAID', '__synthetic__/2025.csv', 'https://example.invalid', REPEAT('a', 64), 1, NOW()),
        (-2, 'PRICE_PAID', '__synthetic__/2025.csv', 'https://example.invalid', REPEAT('b', 64), 1, NOW()),
        (-3, 'ONSPD', '__synthetic__/postcodes.zip', 'https://example.invalid', REPEAT('c', 64), 1, NOW()),
        (-4, 'CPIH_L522', '__synthetic__/l522.csv', 'https://example.invalid', REPEAT('d', 64), 1, NOW());

    BEGIN
        INSERT INTO core.source_file
            (source_file_id, dataset, source_key, source_url, sha256, size_bytes, downloaded_at)
        OVERRIDING SYSTEM VALUE
        VALUES (-5, 'PRICE_PAID', '__synthetic__/2025.csv', 'https://example.invalid', REPEAT('a', 64), 1, NOW());
        RAISE EXCEPTION 'An identical file snapshot was accepted';
    EXCEPTION WHEN unique_violation THEN
        NULL;
    END;

    INSERT INTO staging.price_paid (source_file_id, source_row_number, price)
    VALUES (-1, 1, '635000'), (-2, 1, '635000');
    INSERT INTO staging.cpih (source_file_id, source_row_number, label, value)
    VALUES (-4, 1, 'Title', 'Synthetic CPIH'), (-4, 2, '2025 MAY', '138.0');
    INSERT INTO staging.postcode_directory (source_file_id, source_row_number, pcds)
    VALUES (-3, 1, 'SW1A 1AA');

    BEGIN
        INSERT INTO staging.price_paid (source_file_id, source_row_number) VALUES (-1, 1);
        RAISE EXCEPTION 'A duplicate staging row position was accepted';
    EXCEPTION WHEN unique_violation THEN
        NULL;
    END;

    INSERT INTO core.dim_geography
        (source_file_id, normalized_postcode, display_postcode, country_code)
    VALUES (-3, 'SW1A1AA', 'SW1A 1AA', 'E92000001');
    INSERT INTO core.dim_inflation (source_file_id, month_start, index_value)
    VALUES (-4, DATE '2025-05-01', 138.0), (-4, DATE '2026-03-01', 140.8);
    INSERT INTO core.dim_property_type (property_type_code, property_type_name)
    VALUES ('D', 'Detached')
    ON CONFLICT (property_type_code) DO NOTHING;

    INSERT INTO core.fact_transactions
        (source_file_id, source_row_number, source_transaction_id, price_gbp,
         transfer_date, original_postcode, normalized_postcode, postcode_match_status,
         geography_source_file_id, inflation_source_file_id, property_type_code,
         ppd_category, record_status)
    VALUES
        (-1, 1, '00000000-0000-4000-8000-000000000001', 635000,
         DATE '2025-05-15', 'SW1A 1AA', 'SW1A1AA', 'MATCHED', -3, -4, 'D', 'A', 'A'),
        (-1, 2, NULL, 793020000,
         DATE '2025-05-15', ' ', NULL, 'MISSING_POSTCODE', -3, NULL, NULL, 'B', 'A'),
        (-1, 3, NULL, 1,
         DATE '2025-05-15', 'ZZ1 1ZZ', 'ZZ11ZZ', 'UNMATCHED_POSTCODE', -3, NULL, NULL, 'A', 'A'),
        (-2, 1, '00000000-0000-4000-8000-000000000001', 635000,
         DATE '2025-05-15', 'SW1A 1AA', 'SW1A1AA', 'MATCHED', -3, -4, 'D', 'A', 'C');

    SELECT COUNT(*) INTO synthetic_count
    FROM core.fact_transactions AS f
    LEFT JOIN core.dim_geography AS g
        ON (f.geography_source_file_id, f.matched_postcode) = (g.source_file_id, g.normalized_postcode)
    LEFT JOIN core.dim_inflation AS i
        ON (f.inflation_source_file_id, f.transaction_month) = (i.source_file_id, i.month_start)
    WHERE f.source_file_id IN (-1, -2);
    IF synthetic_count <> 4 OR NOT EXISTS (
        SELECT 1 FROM core.fact_transactions
        WHERE source_file_id = -1 AND source_row_number = 2
          AND ppd_category = 'B' AND price_gbp = 793020000
          AND postcode_match_status = 'MISSING_POSTCODE' AND matched_postcode IS NULL
    ) OR NOT EXISTS (
        SELECT 1 FROM core.fact_transactions
        WHERE source_file_id = -1 AND source_row_number = 3
          AND normalized_postcode = 'ZZ11ZZ' AND matched_postcode IS NULL
    ) THEN
        RAISE EXCEPTION 'Synthetic preservation or lookup cardinality check failed';
    END IF;

    SELECT ROUND(f.price_gbp::NUMERIC * reference.index_value / sale.index_value, 2)
    INTO adjusted_price
    FROM core.fact_transactions AS f
    JOIN core.dim_inflation AS sale
        ON (f.inflation_source_file_id, f.transaction_month) = (sale.source_file_id, sale.month_start)
    JOIN core.dim_inflation AS reference
        ON reference.source_file_id = sale.source_file_id AND reference.month_start = DATE '2026-03-01'
    WHERE f.source_file_id = -1 AND f.source_row_number = 1;
    IF adjusted_price IS DISTINCT FROM 647884.06::NUMERIC THEN
        RAISE EXCEPTION 'March 2026 inflation precision check failed';
    END IF;

    BEGIN
        INSERT INTO core.fact_transactions
            (source_file_id, source_row_number, postcode_match_status, geography_source_file_id)
        VALUES (-1, 1, 'MISSING_POSTCODE', -3);
        RAISE EXCEPTION 'A duplicate fact position was accepted';
    EXCEPTION WHEN unique_violation THEN
        NULL;
    END;
    BEGIN
        INSERT INTO core.fact_transactions
            (source_file_id, source_row_number, original_postcode, normalized_postcode,
             postcode_match_status, geography_source_file_id)
        VALUES (-1, 4, 'ZZ1 1ZZ', 'ZZ11ZZ', 'MATCHED', -3);
        RAISE EXCEPTION 'A nonexistent matched postcode was accepted';
    EXCEPTION WHEN foreign_key_violation THEN
        NULL;
    END;
    BEGIN
        INSERT INTO core.fact_transactions
            (source_file_id, source_row_number, transfer_date, postcode_match_status,
             geography_source_file_id, inflation_source_file_id)
        VALUES (-1, 4, DATE '2025-06-11', 'MISSING_POSTCODE', -3, -4);
        RAISE EXCEPTION 'A nonexistent CPIH month was accepted';
    EXCEPTION WHEN foreign_key_violation THEN
        NULL;
    END;
    BEGIN
        INSERT INTO core.fact_transactions
            (source_file_id, source_row_number, postcode_match_status, geography_source_file_id)
        VALUES (-1, 4, 'UNMATCHED_POSTCODE', -3);
        RAISE EXCEPTION 'A blank postcode with an unmatched status was accepted';
    EXCEPTION WHEN check_violation THEN
        NULL;
    END;
    BEGIN
        INSERT INTO core.dim_inflation (source_file_id, month_start, index_value)
        VALUES (-4, DATE '2025-07-01', 0);
        RAISE EXCEPTION 'A zero CPIH value was accepted';
    EXCEPTION WHEN check_violation THEN
        NULL;
    END;
    BEGIN
        INSERT INTO core.dim_inflation (source_file_id, month_start, index_value)
        VALUES (-4, DATE '2025-05-01', 138.0);
        RAISE EXCEPTION 'A duplicate CPIH observation was accepted';
    EXCEPTION WHEN unique_violation THEN
        NULL;
    END;
END;
$validation$;
