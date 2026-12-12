-- Keep every source transaction row, including revised snapshots and unresolved links.
-- Grain: source file + row position, not UUID. Release selection later chooses
-- the approved snapshots without discarding the history needed for an audit.
CREATE TABLE core.fact_transactions (
    source_file_id BIGINT NOT NULL REFERENCES core.source_file (source_file_id),
    source_row_number BIGINT NOT NULL CHECK (source_row_number > 0),
    source_transaction_id UUID,
    price_gbp BIGINT,
    transfer_date DATE,
    -- Derive the month once so the CPIH join cannot disagree with the sale date.
    transaction_month DATE GENERATED ALWAYS AS (
        transfer_date - (EXTRACT(DAY FROM transfer_date)::INTEGER - 1)
    ) STORED,
    original_postcode TEXT,
    normalized_postcode TEXT,
    postcode_match_status TEXT NOT NULL,
    geography_source_file_id BIGINT NOT NULL REFERENCES core.source_file (source_file_id),
    -- Only confirmed matches receive a foreign-key value; other rows survive.
    matched_postcode TEXT GENERATED ALWAYS AS (
        CASE WHEN postcode_match_status = 'MATCHED' THEN normalized_postcode END
    ) STORED,
    inflation_source_file_id BIGINT,
    property_type_code TEXT REFERENCES core.dim_property_type (property_type_code),
    old_new_code TEXT,
    tenure_code TEXT,
    ppd_category TEXT,
    record_status TEXT,
    PRIMARY KEY (source_file_id, source_row_number),
    CONSTRAINT transaction_transfer_date_check CHECK (ISFINITE(transfer_date)),
    CONSTRAINT transaction_normalized_postcode_check CHECK (
        normalized_postcode IS NOT DISTINCT FROM
        NULLIF(UPPER(REGEXP_REPLACE(original_postcode, '[[:space:]]+', '', 'g')), '')
    ),
    CONSTRAINT transaction_match_status_check CHECK (
        (postcode_match_status = 'MISSING_POSTCODE' AND normalized_postcode IS NULL)
        OR (postcode_match_status IN ('MATCHED', 'UNMATCHED_POSTCODE')
            AND normalized_postcode IS NOT NULL)
    ),
    -- MATCH SIMPLE skips the composite lookup when matched_postcode is NULL.
    -- The separate status checks still distinguish missing from unmatched input.
    CONSTRAINT transaction_geography_fk FOREIGN KEY (geography_source_file_id, matched_postcode)
        REFERENCES core.dim_geography (source_file_id, normalized_postcode) MATCH SIMPLE,
    CONSTRAINT transaction_inflation_month_check CHECK (
        inflation_source_file_id IS NULL OR transfer_date IS NOT NULL
    ),
    -- Missing CPIH remains visible instead of causing the transaction to be lost.
    CONSTRAINT transaction_inflation_fk FOREIGN KEY (inflation_source_file_id, transaction_month)
        REFERENCES core.dim_inflation (source_file_id, month_start) MATCH SIMPLE
);
