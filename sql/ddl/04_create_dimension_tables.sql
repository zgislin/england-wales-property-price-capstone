-- Geography answers where, using the selected ONSPD file as the boundary context.
CREATE TABLE core.dim_geography (
    source_file_id BIGINT NOT NULL REFERENCES core.source_file (source_file_id),
    normalized_postcode TEXT NOT NULL,
    display_postcode TEXT NOT NULL,
    introduction_month DATE,
    termination_month DATE,
    country_code TEXT,
    region_code TEXT,
    local_authority_code TEXT,
    PRIMARY KEY (source_file_id, normalized_postcode),
    CONSTRAINT geography_postcode_check CHECK (
        normalized_postcode <> ''
        AND normalized_postcode = UPPER(REGEXP_REPLACE(display_postcode, '[[:space:]]+', '', 'g'))
    ),
    CONSTRAINT geography_introduction_month_check CHECK (
        ISFINITE(introduction_month) AND EXTRACT(DAY FROM introduction_month) = 1
    ),
    CONSTRAINT geography_termination_month_check CHECK (
        ISFINITE(termination_month) AND EXTRACT(DAY FROM termination_month) = 1
    ),
    CONSTRAINT geography_month_order_check CHECK (termination_month >= introduction_month)
);

-- One finite, positive L522 index per month per file snapshot.
CREATE TABLE core.dim_inflation (
    source_file_id BIGINT NOT NULL REFERENCES core.source_file (source_file_id),
    month_start DATE NOT NULL,
    index_value NUMERIC NOT NULL,
    PRIMARY KEY (source_file_id, month_start),
    CONSTRAINT inflation_month_start_check CHECK (
        ISFINITE(month_start) AND EXTRACT(DAY FROM month_start) = 1
    ),
    CONSTRAINT inflation_positive_finite_check CHECK (
        index_value > 0 AND index_value < 'Infinity'::NUMERIC
    )
);

-- The loader will populate the five publisher codes and their labels.
CREATE TABLE core.dim_property_type (
    property_type_code TEXT PRIMARY KEY,
    property_type_name TEXT NOT NULL UNIQUE,
    CONSTRAINT property_type_code_check CHECK (property_type_code IN ('D', 'S', 'T', 'F', 'O')),
    CONSTRAINT property_type_name_check CHECK (BTRIM(property_type_name) <> '')
);
