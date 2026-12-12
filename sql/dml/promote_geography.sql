-- Input: one validated ONSPD source_file_id, bound by the loader.
-- Keep snapshot + compact postcode as the grain so later releases can coexist.
-- Empty optional publisher codes/dates become NULL, not invented geography.
INSERT INTO core.dim_geography (
    source_file_id, normalized_postcode, display_postcode, introduction_month,
    termination_month, country_code, region_code, local_authority_code
)
SELECT source_file_id,
       UPPER(REGEXP_REPLACE(pcds, '[[:space:]]+', '', 'g')),
       pcds,
       MAKE_DATE(LEFT(dointr, 4)::INTEGER, RIGHT(dointr, 2)::INTEGER, 1),
       CASE WHEN doterm <> '' THEN
           MAKE_DATE(LEFT(doterm, 4)::INTEGER, RIGHT(doterm, 2)::INTEGER, 1)
       END,
       NULLIF(ctry25cd, ''), NULLIF(rgn25cd, ''), NULLIF(lad25cd, '')
FROM staging.postcode_directory
WHERE source_file_id = %s;
