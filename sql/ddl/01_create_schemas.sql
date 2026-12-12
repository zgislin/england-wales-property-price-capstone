-- Create the three project namespaces in an empty development database.
-- Separate raw copies, validated records and reports so each layer has one job.
-- staging preserves the publisher's shape, including values not yet converted.
CREATE SCHEMA staging;
-- core adds typed keys and relationships while retaining source provenance.
CREATE SCHEMA core;
-- analytics selects approved releases and exposes reporting definitions.
CREATE SCHEMA analytics;
