# Dashboard setup on this Mac

The Mac setup uses PostgreSQL 19 from `/Applications/Postgres.app`, a project-local database cluster in `.local/postgres`, and the Python environment in `.venv`. Administrator credentials are stored in `.env`; the separate dashboard login uses `.env.dashboard`. These files and the database cluster are Git-ignored. Keep the generated credentials local.

PostgreSQL, the `property_capstone_dev` database and both logins are prepared on this Mac. The server listens only on `127.0.0.1:5432`. The current setup builds a fresh release from official downloads. The dashboard is ready only after ingestion, validation and the final release check succeed.

Verified on 12 December 2026: the local release contains **31,258,759 sales** across 1995–2025 from 37 selected property files, 62 national summary rows and 653,820 annual postcode aggregate rows. The four top-ten ranking tables cover **30,590,221 eligible residential sale records**. All **138 tests passed with live checks enabled**, including both ranking populations, the landing overview, market map, quarterly sales, full and partial-postcode home searches and restricted-login checks. The dashboard homepage and health endpoint returned HTTP 200.

## Build from official downloads

Run these commands from the repository root with the local PostgreSQL server running. They create the schemas, acquire the base 2025 and reference files, freeze the complete 1995–2025 selection, download the remaining property files, and load the base year and lookup dimensions.

If the project-local server is stopped, start it first with `/Applications/Postgres.app/Contents/Versions/19/bin/pg_ctl -D .local/postgres -l .local/postgres/server.log -w start`.

```sh
.venv/bin/python -m src.database --setup
.venv/bin/python -m src.ingest
.venv/bin/python -m src.historical assess
.venv/bin/python -m src.historical download
.venv/bin/python -m src.load
.venv/bin/python scripts/build_dashboard_release.py
```

The build runner profiles the selected raw files, ingests and reconciles the historical years, runs independent audits, builds the analytical layer and national cache, exports and validates the reports, applies dashboard grants, publishes the release, and prepares the postcode, property-search, market-map and top-ten ranking results. It finishes with `src.dashboard_data --check`. These are substantial local batch jobs; keep the selected files and manifest stable throughout the build.

On an already prepared database, build or refresh only the full-history top-ten rankings with `.venv/bin/python -m src.property_rankings --refresh`. The page reads a compact cache tied to the validated release; it does not scan raw sales when a visitor opens it.

For the budget explorer and comparable sales, run `.venv/bin/python -m src.buyer_tools`. Prepare official affordability, rent and house-price index evidence with `.venv/bin/python -m src.housing_context --refresh`. The build runner includes both stages. Optional EPC measurements need an authorised local CSV; [source and import instructions](housing_context.md) explain the dates and matching rules.

The buying-tools update passed **210 tests with live checks enabled**. Budget, comparable-sale, price-change and official-context pages use the existing registered sales release. Their new data and query functions were prepared locally, and the budget and context layouts were checked in the browser. No EPC CSV was available, so measured floor areas and energy ratings require the documented optional import.

Acquisition records each file's source URL, download time, size and SHA-256 in `data/raw/manifest.json`. The historical selection pins those downloaded bytes. Current publisher files can differ from the earlier team's snapshots, so measured counts and prices may differ from the previous audit. Validation compares this build against its own independently measured source profile.

Read `.local/build_status.json` for the current stage, completed stages, failure status and the current log path. Per-stage logs are under `.local/build_logs/`. The runner stops at the first failed stage and does not automatically skip stages from an earlier run. After reviewing the failure and confirming the preceding stages succeeded, resume explicitly; for example, if profiling completed:

```sh
.venv/bin/python scripts/build_dashboard_release.py --start-at load-history
```

Use `--help` to see the available stage names. Historical ingestion commits one whole year at a time and verifies already committed years on a rerun. The [historical ingestion guide](historical_ingestion.md) explains recovery and reconciliation.

## Restore an existing release instead

A matching backup and evidence package from the other computer can be used as an alternative to a fresh download build. Copy these items from the original project, preserving the relative paths:

- `backups/property_capstone_dev-20261202-113808.dump` and its checksum sidecar.
- `data/raw/manifest.json`.
- The complete `data/historical/` folder, including the selection, profile, audit and business-analysis JSON files. Include `business_analysis/property_rankings.json` for **Top 10 rankings**.

The original CSVs and postcode ZIP are needed only for a full replay. A database restore still requires the matching compact evidence above. Verify the copied backup against its recorded checksum and follow the [backup and recovery guide](local_backup.md). Use a fresh target rather than replacing a database already populated by the download build, then apply the [dashboard reader grants](security_review.md#recreate-the-local-account).

After restoration and grant setup, register and check the copied release from the repository root:

```sh
.venv/bin/python -m src.dashboard_data --publish-existing
.venv/bin/python -m src.dashboard_data --check
```

Follow the [team setup guide](team_setup.md) for postcode refresh and the property-search and market-map functions required by their dashboard pages. If the copied package lacks `property_rankings.json` or its signature differs from the restored release, run `.venv/bin/python -m src.property_rankings --refresh` using the project administrator configuration. The core release check does not validate this separately pinned ranking cache.

## Start and stop the local services

Start the app from any directory with the script's full path, or from the repository root:

```sh
./scripts/start_dashboard.sh
```

The script starts the existing project-local PostgreSQL cluster when needed, verifies the release, and launches Streamlit only after validation succeeds. It does not initialize a cluster, restore a backup, or change the evidence. Open [the local dashboard](http://127.0.0.1:8501). **Ctrl+C** stops Streamlit; PostgreSQL continues running. Stop only this project's PostgreSQL server with:

```sh
./scripts/stop_postgres.sh
```

The PostgreSQL log is `.local/postgres/server.log`. If port 5432 is already occupied, resolve the conflicting service before starting the project-local server.
