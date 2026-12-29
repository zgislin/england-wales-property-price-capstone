# England and Wales Property Price Analysis

This capstone follows recorded property sales in England and Wales from 1995 to 2025. It combines HM Land Registry sales, the ONS Postcode Directory and ONS CPIH inflation data.

The project takes you through a complete data-engineering workflow: obtain the source files, check their quality, load PostgreSQL, build trustworthy analytical results and serve them in a Streamlit dashboard. The verified local release contains **31,258,759 sales**. Its counts come from the selected source files and are checked independently after loading.

The dashboard includes national price trends, regional and property-type comparisons, postcode analysis, a housing-market map and individual sale histories. **Find a home** accepts full postcodes or prefixes: `LS1` also finds postcodes beginning `LS10` through `LS19`. **Top 10 rankings** compares the most-traded homes, busiest full postcodes, largest positive recorded price increases in pounds and most-expensive homes. Estimates and the mortgage income calculator are illustrative; the source data records completed sales.

**Budget explorer** shows exact local price ranges and the share of recorded sales within a budget, with new-build and tenure comparisons. Selected homes now include recent comparable sales, annualised nominal and real price changes, and editable monthly mortgage scenarios. **Local housing context** adds official ONS affordability and rents, plus the UK House Price Index. EPC import support can add floor area, energy ratings and price per square metre when an authorised CSV is available.

## Skills you will learn

| Skill | What you will practise | Start here |
| --- | --- | --- |
| Python for data engineering | Organise a project into modules, use command-line arguments, write reusable functions and process records with iterators. | [Source-code reading guide](src/README.md), [configuration](src/config.py) |
| Data acquisition | Stream large HTTP downloads, retry temporary failures, validate CSV and ZIP formats and safely extract archives. | [Acquisition](src/ingest.py) |
| Data profiling and quality | Measure missing values, invalid codes, date coverage, duplicates and exact medians before trusting a dataset. | [Initial profiling](src/profile.py), [historical profiling](src/historical_profile.py) |
| Cleaning and transformation | Normalise postcodes, parse dates and prices, validate categories and distinguish missing values from unmatched lookups. | [Cleaning rules](src/clean.py) |
| Relational modelling | Separate raw staging tables from clean facts and dimensions. Use primary keys, foreign keys, constraints and schemas to express data rules. | [Schema definitions](sql/ddl/README.md), [database design](docs/database_design.md) |
| Bulk loading and ETL | Use PostgreSQL `COPY`, join reference data to transactions and reconcile source, staging and final row counts. ETL means extract, transform and load. | [Base loader](src/load.py), [promotion SQL](sql/dml/README.md) |
| Reliable and repeatable pipelines | Commit a whole reporting year together, roll back incomplete work and safely resume already loaded years. This is part of making a pipeline idempotent: rerunning it does not add duplicate data. | [Historical loader](src/load_history.py), [build runner](scripts/build_dashboard_release.py) |
| Provenance and reproducibility | Record source URLs, timestamps and SHA-256 fingerprints; pin the selected file versions; check that reports belong to the same release as the database. | [Historical selection](src/historical.py), [release checks](src/dashboard_data.py) |
| Analytical SQL and statistics | Write joins, common table expressions, grouped aggregates, window functions and ranking queries. Calculate medians at the correct grain, group recorded home identities and resolve ranking ties consistently. Compare nominal with inflation-adjusted prices. | [Analytical layer](src/analytics.py), [business and ranking queries](sql/dql/README.md) |
| Performance and scale | Choose useful indexes, inspect query plans, precompute materialized views and rankings, keep batch jobs within memory limits and paginate indexed address searches. | [Indexes](sql/ddl/06_create_indexes.sql), [postcode aggregates](src/postcode_analysis.py), [home search](src/property_sales.py), [ranking cache](src/property_rankings.py) |
| Database security | Keep credentials outside Git, bind query parameters, separate administrator and dashboard logins and give the dashboard only the reads it needs. | [Connections](src/database.py), [reader permissions](sql/dcl/dashboard_reader.sql), [security guide](docs/security_review.md) |
| Testing and independent validation | Use pytest fixtures, parameterized tests, mocks, small synthetic datasets, rolled-back database probes and live dashboard checks. Compare SQL results with separately measured source evidence. | [Tests](tests/), [historical audit](src/history_audit.py), [business validation](src/business_validation.py) |
| Delivering a data product | Turn validated aggregates into readable charts, explain filters and missing coverage, distinguish an observed sale from a projection and provide downloadable results. | [Dashboard](dashboard.py), [chart helpers](src/dashboard_charts.py), [user guide](docs/dashboard_user_guide.md) |
| Combining independent datasets | Match official area codes and dates, preserve suppressed values, distinguish employee earnings from household income, and audit conservative address matches. | [Housing context](src/housing_context.py), [EPC import](src/epc_data.py), [source guide](docs/housing_context.md) |
| Git and technical communication | Review changes, commit code and documentation together, keep generated data out of the repository and document how another person can reproduce the work. | [.gitignore](.gitignore), [team setup](docs/team_setup.md) |

## How the data moves

For a feature-by-feature map of the code, design decisions and exact files to open, see the [project feature map](docs/feature_map.md). It is intended as the quickest navigation page for learners and GitHub reviewers.

```mermaid
flowchart LR
    A[Official CSV and ZIP files] --> B[Validate and profile]
    B --> C[PostgreSQL staging tables]
    C --> D[Clean facts and dimensions]
    D --> E[Audited reports and caches]
    E --> F[Streamlit dashboard]
```

Staging preserves the received fields so loading can be checked against the source. Facts record individual sales; dimensions provide shared descriptions such as geography, property type and monthly inflation. Reports and caches contain smaller summaries, which lets the dashboard answer questions without recomputing every median on each interaction.

## A learning path through the code

1. Read [the source-code guide](src/README.md), then follow `config.py` → `ingest.py` → `profile.py`. Learn what arrives and how the project checks it.
2. Read `clean.py`, the numbered schema scripts and `load.py`. Follow one record from raw text to a typed transaction with reference keys.
3. Read `historical.py`, `historical_profile.py` and `load_history.py`. Explore why large jobs need frozen inputs, bounded memory and checkpoints.
4. Read `analytics.py`, the business SQL and the audit modules. Check why an overall median must be calculated from sales rather than averaged from subgroup medians. Follow `property_rankings.py` and its SQL to see how recorded addresses become homes and how small candidate lists can preserve exact top-ten results.
5. Read `dashboard_data.py`, `dashboard_charts.py` and `dashboard.py`. Follow one filter selection from release verification to a displayed chart.
6. Read the matching tests as you go. Start with the small fixtures before running a full data build. Try changing a fixture's postcode, category or price and predict which check should fail.

The code uses docstrings to explain each module's role and comments to explain important choices. Existing streaming, database and numerical techniques are kept where the size or accuracy of the data requires them. The project demonstrates a local Python/PostgreSQL pipeline; cloud deployment, distributed processing and production scheduling would be further learning work.

## Run locally

A clean clone contains the application code and configuration templates. The PostgreSQL database, passwords and validated analytical evidence are Git-ignored and must be set up separately. Follow the [team setup guide](docs/team_setup.md) to obtain the matching database and evidence package, configure the administrator `.env` and the separate dashboard reader `.env.dashboard`, and register the release.

After installing `requirements.txt`, check the setup before starting the dashboard. From the repository root on macOS or Linux:

```sh
.venv/bin/python -m src.dashboard_data --check
.venv/bin/python -m streamlit run dashboard.py --server.address 127.0.0.1
```

On Windows, use your project environment's `python -m src.dashboard_data --check` and `python -m streamlit run dashboard.py --server.address 127.0.0.1`. Resolve any reported missing files or database configuration before launching.

For this Mac's PostgreSQL setup, data transfer and launcher scripts, follow [the Mac setup guide](docs/mac_setup.md).

Open the [local dashboard](http://127.0.0.1:8501). The [dashboard guide](docs/dashboard_user_guide.md) explains the available views and how the estimates are calculated.

On the prepared Mac setup, `./scripts/start_dashboard.sh` starts the local database when needed, checks the release and launches the app. `./scripts/stop_postgres.sh` stops this project's database when you have finished.

For an existing complete release, prepare the new buying tools and official context with:

```sh
.venv/bin/python -m src.buyer_tools
.venv/bin/python -m src.housing_context --refresh
```

The first command installs bounded read-only query functions. The second downloads the named official releases and prepares a small local cache. To add EPC measurements, obtain an authorised domestic EPC CSV and run `.venv/bin/python -m src.epc_data --import-csv /path/to/certificates.csv`. The [housing-context guide](docs/housing_context.md) explains sources, dates and missing-data behaviour.

## Check your work

Run the standard tests from your project environment:

```sh
.venv/bin/python -m pytest -q
```

Tests needing the full local database are skipped by default, so you can study most of the code using small fixtures. After preparing the complete release, run the live checks on macOS or Linux:

```sh
CAPSTONE_TEST_DB=1 CAPSTONE_TEST_DASHBOARD=1 .venv/bin/python -m pytest -q
```

See the [testing guide](docs/dashboard_testing.md) for Windows commands and more detail. A successful test run is one part of verification; the loaders and audit commands also check the measured data during a build.

## Practical boundaries

The database, downloaded files, generated evidence and real credentials are Git-ignored. A clone needs the [team setup](docs/team_setup.md) or [Mac build instructions](docs/mac_setup.md) before it can serve the full dashboard. Full-history work uses substantial disk space and can take time; keep it separate from the small fixture-based learning exercises.

Prices describe properties that sold. A change in the mix of those properties can change a median without representing the change in value of an individual home. The dashboard's estimates use local historical trends and do not incorporate a home's condition, floor area or future market events.
