# Historical PostgreSQL ingestion

The [snapshot policy](source_snapshot_policy.md) selects complete reporting years from 1995 through 2025 and excludes provisional 2026. The customer brief starts in 1995 and leaves comparison periods to sponsor agreement. March 2026 remains the inflation reference month. The loader uses the locally verified 37-file selection and the independently measured [source profile](historical_data_profile.md).

## Run or resume

Run commands from the repository root with the existing Python environment and local `.env`. On this Windows workspace, substitute `.\.venv\tools\python.exe` if the usual virtual environment interpreter is unavailable.

```powershell
python -m src.load_history --year 1995
python -m src.load_history --year 1995 --verify
python -m src.load_history --range 1996 2024
python -m src.load_history --all --verify
python -m src.history_audit
python -m pytest -q
```

`--year`, `--range START END` and `--all` select an inclusive reporting period. Without `--verify`, a year already committed is reconciled and skipped. The original 2025 snapshot is always verification-only. Verification fails if the requested year is absent.

The optional `--tune` flag enables transaction-local LZ4 WAL compression and prefers indexed scans for promotion on the growing staging table. Use it only on a server with LZ4 support and a role allowed to set `wal_compression`. The default does not require that tuning privilege.

1. Check the confirmed database and catalog. Verify the exact selected CSVs against the acquisition manifest and confirm they are the files used for profiling. Reject any registry snapshot outside the approved selection.
2. Reuse the existing postcode and CPIH dimensions by file checksum. Confirm their coverage and the March 2026 value of 140.8.
3. Use one PostgreSQL transaction per year. Both parts of a split year are staged before either can commit. Python validates and streams raw records to COPY. The existing SQL promotes facts using left joins and the selected release keys.
4. Match the database counts against the measured source profile before commit, including counts by file, postcode coverage, categories, CPIH coverage and date and price ranges.

Progress receipts are written under ignored `data/historical/ingestion/`. The PostgreSQL registry is the durable record of the committed snapshots. A rolled-back year leaves neither a partial registry nor partial facts. If a process stops after commit but before writing a receipt, rerunning identifies and verifies the committed file bundle. The loader stops at the first failed year. Fix the reported discrepancy and rerun the selected range. Earlier commits remain available.

## Inspect in DBeaver

Open [verify_history.sql](../sql/dql/verify_history.sql) in a SQL editor attached to `property_capstone_dev`. Confirm the database name in the editor toolbar and select **Execute SQL Script**. The first result reports the database, number of facts and date coverage. Other result grids show annual totals, postcode and inflation matching, categories, duplicate checks, snapshots and storage. The SQL runs in a read-only transaction. Full-population joins and duplicate checks can take longer than the catalog queries.

With the approved local database available, set `$env:CAPSTONE_TEST_DB = '1'` in PowerShell before running pytest to include the live rollback test. It uses one temporary table in the connection and leaves the project schemas untouched.
