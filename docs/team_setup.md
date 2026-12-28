# Reproduce the capstone on a teammate's computer

A clean clone contains Python, SQL and configuration templates. It does not contain the PostgreSQL database, local passwords or pinned evidence package; these are Git-ignored. Installing the dependencies alone does not prepare a dashboard release. Use Python 3.12 for parity with the audited environment. PostgreSQL 19.0 was verified locally. The connector checks for version 15 or later, and a full restore or replay on other versions requires validation.

### Windows PowerShell

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pytest -q
```

The existing project runtime may use `.\.venv\tools\python.exe`. Use whichever interpreter belongs to your project environment. If activation is restricted, use the full executable path. If pytest cannot access its default temporary directory, use the unique temp-directory command in the [test guide](dashboard_testing.md).

### macOS or Linux

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m pytest -q
```

These commands follow the standard virtual environment layout. End-to-end tests ran on Windows. Use a locally installed PostgreSQL instance and install the matching client tools if you will perform an approved restore.

## Choose the sample or full path

1. Open the project repository. Use an existing Python environment or create one as described in the README. Run `python -m pip install -r requirements.txt`.
2. Set up the dedicated local PostgreSQL database `property_capstone_dev` and its approved analytical release. Obtain the matching database backup and evidence package from the release owner, following the [backup and recovery guide](local_backup.md) for cross-machine transfer and restore. For a full replay, follow the [database design](database_design.md), [historical ingestion](historical_ingestion.md) and [analytical layer](analytical_layer.md) guides and coordinate snapshot selection with the team.
3. Copy `.env.example` to `.env` when creating the configuration for the first time. Set `PGHOST=localhost`, `PGPORT=5432`, `PGDATABASE=property_capstone_dev` and `PGUSER` for your local database. Enter your password after `PGPASSWORD=` in the local editor. Keep it out of chat, screenshots and terminal commands. An environment variable takes precedence over `.env`. The password file and large data files are Git-ignored.
4. Create the dedicated `dashboard_reader` login and apply `sql/dcl/dashboard_reader.sql` as the local database administrator, following the [account and grant instructions](security_review.md#recreate-the-local-account). Copy `.env.dashboard.example` to `.env.dashboard` and enter that login's password after `DASHBOARD_PGPASSWORD=` in the local editor. Keep its host, port and database consistent with the local target. The dashboard uses this separate configuration; `.env` alone is insufficient. `DASHBOARD_PGPASSWORD` in the environment overrides the file.
5. Install the approved compact analytical outputs and their corresponding evidence, or regenerate them under the same release. Follow the [release and refresh instructions](dashboard_architecture.md#release-and-refresh), including `python -m src.dashboard_data --publish-existing` to register the verified outputs locally.
6. Run `.venv/bin/python -m src.dashboard_data --check` on macOS or Linux, or `python -m src.dashboard_data --check` in your Windows project environment. This read-only check verifies the local release against its evidence and database. Resolve any reported setup problems, then start the app with your environment's `python -m streamlit run dashboard.py --server.address 127.0.0.1`.
7. Open `http://127.0.0.1:8501`. Press **Ctrl+C** in the Streamlit terminal when finished.

For **Find a home**, run `python -m src.property_sales` once per database using the project administrator configuration. This installs a full-postcode lookup callable by the dashboard reader.

For **Budget explorer**, recent comparable sales and the richer selected-home history, run `python -m src.buyer_tools` after registering the release. For **Local housing context**, restore the matching `business_analysis/housing_context.json`, or run `python -m src.housing_context --refresh` to acquire and prepare the named official sources. Optional EPC measurements need an authorised CSV import. See the [buying tools and source guide](housing_context.md).

For full-postcode rankings and quarterly regional sales counts on the **Housing market map**, run `python -m src.market_map` once per database using the same administrator configuration.

For **Top 10 rankings**, copy the matching `data/historical/business_analysis/property_rankings.json` from the release owner, or run `python -m src.property_rankings --refresh` after registering the complete release. Refresh uses the project administrator configuration and scans the approved residential sales as a maintenance job. The page reads only the compact JSON file and checks its separate release signature. `src.dashboard_data --check` and `--publish-existing` do not build or validate this additional cache; a missing or stale file produces setup guidance on the rankings page.

**Compact development.** In a fresh dedicated local database, run `python -m src.database --setup`, then `python -m src.load` with the approved 2025 CSV, CPIH CSV, ONSPD ZIP and matching acquisition manifest. This supports sample ingestion and database checks. Dashboard release validation expects the complete 1995–2025 data and supporting evidence. A sample database cannot serve those full-release KPIs.

**Full verified release.** Use an approved restore plus the compact evidence package, or replay the pinned original files. A restore-based presenter needs `data/raw/manifest.json`, `data/historical/selection.json`, `data/historical/profile.json`, `data/historical/analytics_audit.json`, and the following files in `data/historical/business_analysis/`: `national.json`, `region.json`, `country_type.json`, `postcode.json`, `quality.json`, `country_type_growth.json`, `check_national.json` and `check_median.json`. Include `property_rankings.json` to present **Top 10 rankings**, or rebuild it as described above. Recreate the core release registration with `python -m src.dashboard_data --publish-existing`. Full replay also needs the original raw bytes for all selected files. Live tests additionally need the approved local target, available release and prepared page-specific results.

If the check reports missing evidence files, obtain the complete matching package above and the database restore from the release owner. `--publish-existing` validates existing evidence; it does not download or recreate it. If only `data/historical/business_analysis/dashboard_release.json` is missing and the matching evidence and database are already present, run `python -m src.dashboard_data --publish-existing`, then repeat `--check`. For unreadable or changed evidence, restore or regenerate the intended release using the [release and refresh instructions](dashboard_architecture.md#release-and-refresh).

For a fresh full replay, start with the compact path above, then follow the sequence below. This sequence writes to a dedicated new database and should be scheduled by the release owner. Avoid retrieving current publisher files to substitute for a pinned version, because several sources can revise in place.

```sh
python -m src.historical profile
python -m src.load_history --all
python -m src.history_audit
python -m src.analytics
python -m src.analytics --cache-national
python -m src.analytics_audit
python -m src.analysis national quality postcode check_national check_median region country_type
python -m src.analysis country_type_growth
python -m src.business_validation
python -m src.dashboard_data --publish-existing
python -m src.postcode_analysis --refresh
python -m src.buyer_tools
python -m src.property_rankings --refresh
python -m src.housing_context --refresh
python -m streamlit run dashboard.py --server.address 127.0.0.1
```

Provision PostgreSQL disk headroom as described in the [deployment plan](team_deployment_plan.md). Ingestion and full scans take time. In the full release, confirm **31,258,759 source transactions**, **62 national cache rows** and the **1995–2025** range. Onboarding is complete when a second teammate repeats the smoke test from a clean checkout and records the outcome.

The same setup works for each teammate without edits to application code. For local least privilege, a database administrator can create a dashboard login allowed to connect and read the national cache, approved snapshot, source registry, reference release and inflation dimension. It needs access to the containing schemas and the existing growth function, and needs no write privileges. The application also starts its own transactions in read-only mode.

A future shared database needs an approved change to the existing local-only connection guard. Use an allowlisted host, TLS with certificate verification, a dedicated read-only role and the team's secret store. Coordinate a single approved aggregate release across machines. Keep the local database port private.
