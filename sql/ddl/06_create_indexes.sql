-- PK and UNIQUE constraints already supply indexes for their own keys.
-- Start with date filters, geography joins, CPIH references and revision review.
CREATE INDEX fact_transactions_transfer_date_idx
    ON core.fact_transactions (transfer_date);

CREATE INDEX fact_transactions_geography_idx
    ON core.fact_transactions (geography_source_file_id, matched_postcode, transfer_date)
    WHERE matched_postcode IS NOT NULL;

CREATE INDEX fact_transactions_inflation_idx
    ON core.fact_transactions (inflation_source_file_id, transaction_month)
    WHERE inflation_source_file_id IS NOT NULL;

CREATE INDEX fact_transactions_source_uuid_idx
    ON core.fact_transactions (source_transaction_id)
    WHERE source_transaction_id IS NOT NULL;

CREATE INDEX dim_geography_region_idx
    ON core.dim_geography (source_file_id, country_code, region_code);
