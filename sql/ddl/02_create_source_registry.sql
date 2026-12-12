-- Register an immutable file snapshot before staging any of its rows.
-- A URL can change: the checksum distinguishes revisions of the same source key.
-- The identity key keeps downstream foreign keys small; UNIQUE prevents loading
-- the identical dataset/key/checksum snapshot twice while allowing revised files.
CREATE TABLE core.source_file (
    source_file_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    dataset TEXT NOT NULL,
    source_key TEXT NOT NULL,
    release_label TEXT,
    source_url TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    size_bytes BIGINT NOT NULL,
    downloaded_at TIMESTAMPTZ NOT NULL,
    registered_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT source_file_dataset_check
        CHECK (dataset IN ('PRICE_PAID', 'CPIH_L522', 'ONSPD')),
    CONSTRAINT source_file_key_check CHECK (BTRIM(source_key) <> ''),
    CONSTRAINT source_file_url_check CHECK (BTRIM(source_url) <> ''),
    CONSTRAINT source_file_sha256_check CHECK (sha256 ~ '^[0-9a-f]{64}$'),
    CONSTRAINT source_file_size_check CHECK (size_bytes > 0),
    CONSTRAINT source_file_snapshot_key UNIQUE (dataset, source_key, sha256)
);
