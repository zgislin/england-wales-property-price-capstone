# Load the initial data into PostgreSQL

For the approved 1995–2025 snapshots, use the separate [historical loader](historical_ingestion.md). The initial command below is intended for the original three-snapshot setup.

From the repository root, with the environment and ignored `.env` set up, run:

```powershell
python -m pip install -r requirements.txt
python -m src.database
python -m src.load
python -m src.load
python -m pytest -q
```

If using the project-local Windows runtime, replace `python` with `.\.venv\tools\python.exe`. The first load requires the six DDL scripts to have been applied. The repeated load checks that counts and selected snapshot IDs remain stable.

1. Connect to `property_capstone_dev` using the existing credential configuration. Verify the server target and existing schema. Recompute the publisher checksums and the checksum of the extracted national CSV against the acquisition manifest.
2. Begin the database work under a transaction-level lock. Register each exact source file and record its checksum, download timestamp, source URL and release. Reject a partial or different snapshot set in this database. This keeps revised property files out of the initial analytical population.
3. Stream the original CSV fields via PostgreSQL `COPY FROM STDIN` into the three staging tables. COPY sends rows through one bulk command per table. Python holds one large-file record at a time and logs every 250,000 rows. Small CPIH and geographic lookup files fit in memory. The postcode staging row number excludes the header and starts at one.
4. Populate geography, monthly inflation and property type. Run a set-based SQL insert for the property fact. PostgreSQL performs the two release-scoped joins together, using unique lookup keys to keep at most one match per transaction.
5. Check staging counts, dimension totals, monthly index values, fact counts and inflation completeness before commit. Print the final reconciliation as JSON only after commit. The replay validates the same files and reads the database without inserting rows. Geography cleaning counters are reported on the write run.

Python handles source formats, official lookup names, file fingerprints and record-level diagnostics. SQL handles millions of relational joins and casts close to the database, while primary and foreign keys verify lookup integrity.

If a run fails before commit, PostgreSQL rolls back the registry, staging and core rows together. Fix the reported issue and rerun the same command. If the database has a different snapshot set, resolve which releases should be active before loading again. The initial loader has no replacement or deletion mode. Large writes use PostgreSQL disk and transaction log space, so allow several gigabytes for the initial load. Raw files are read-only inputs.

The implementation is in [src/clean.py](../src/clean.py), [src/load.py](../src/load.py), [geography promotion SQL](../sql/dml/promote_geography.sql) and [transaction promotion SQL](../sql/dml/promote_transactions.sql). The targeted tests are in [tests/test_load.py](../tests/test_load.py).

To inspect the initial load in DBeaver, open an SQL editor on `property_capstone_dev`, select a statement and press **Ctrl+Enter**. The first query lists the exact file IDs. The second shows the three postcode status counts separately for each file.

```sql
SELECT source_file_id, dataset, source_key, release_label, sha256
FROM core.source_file
ORDER BY source_file_id;

SELECT source_file_id, postcode_match_status, COUNT(*) AS transactions
FROM core.fact_transactions
GROUP BY source_file_id, postcode_match_status
ORDER BY source_file_id, postcode_match_status;
```
