# England and Wales Property Price Capstone

This capstone project turns public property transaction data into an interactive view of the housing market in England and Wales. The Python pipeline acquires and validates HM Land Registry Price Paid Data, ONS inflation data and the ONS Postcode Directory. PostgreSQL stores the approved data release and serves analytical summaries to a local Streamlit dashboard.

The dashboard covers recorded sales from 1995 to 2025. You can:

- Track median sale prices, transaction counts and price changes nationally, by region and by property type, in nominal or inflation-adjusted pounds.
- Explore a regional heat map with a year slider, postcode price rankings, and annual or quarterly sales-volume leaders.
- Search by full postcode and house number or name to see recorded sales, a local price trend, a regression-based future price estimate and an illustrative mortgage income estimate.
- Inspect source coverage, calculation methods and data-quality checks.

The repository includes Python source, SQL, tests, setup instructions and configuration templates. To reproduce a populated dashboard, follow the [team setup guide](docs/team_setup.md) for the PostgreSQL release and evidence package. Use the [data sources guide](guidance_docs/data-sources.md) to obtain the underlying public datasets.

This snapshot builds on the original team capstone repository. The underlying datasets and map boundaries retain their respective source terms.

## Launch the dashboard

From the repository root, use your project Python environment. PostgreSQL and the validated analytical exports must already be available. The dashboard uses the restricted `dashboard_reader` login in `.env.dashboard`. Keep the existing administrative connection in `.env`. Register the reviewed analytical release once before launching. [Local login setup](docs/security_review.md)

```powershell
.\.venv\tools\python.exe -m pip install -r requirements.txt
.\.venv\tools\python.exe -m src.dashboard_data --publish-existing
.\.venv\tools\python.exe -m streamlit run dashboard.py --server.address 127.0.0.1
```

Open [the local dashboard](http://127.0.0.1:8501) and press **Ctrl+C** in the terminal to stop it. With an activated standard virtual environment, use `python` in place of the full executable path.

- [Dashboard user guide](docs/dashboard_user_guide.md)
- [Annual postcode exploration and aggregate refresh](docs/postcode_exploration.md)
- [Architecture and refresh](docs/dashboard_architecture.md)
- [Performance measurements](docs/dashboard_performance.md)
- [Test and validation results](docs/dashboard_testing.md)
- [Team setup and credentials](docs/team_setup.md)

## Personal-use operations

The current roadmap is local security, verified backups and recovery practice. [Local security and password setup](docs/security_review.md) · [PostgreSQL backup and restore instructions](docs/local_backup.md)

The existing team deployment plan is retained for reference. Shared infrastructure and public deployment are outside the current personal-use roadmap.

## Final audit and handover

- [Technical audit and measured evidence](docs/final_technical_audit.md)
- [Original requirements completion matrix](docs/requirements_completion_matrix.md)
- [Security review](docs/security_review.md) and [team PostgreSQL deployment plan](docs/team_deployment_plan.md)
- [Known limitations](docs/known_limitations.md) and [final delivery checklist](docs/final_delivery_checklist.md)

A clean checkout can run the offline tests. Reproducing the exact dashboard also requires the approved PostgreSQL release, frozen source manifest and analytical evidence package. Use the [team setup guide](docs/team_setup.md) for the compact development and full-release paths.

## Project guidance

Start with the [customer brief](guidance_docs/customer-brief.md). The documents in [guidance_docs/](guidance_docs/) contain the project requirements and delivery guidance:

| Document                                                        | What it covers                                                  |
| --------------------------------------------------------------- | --------------------------------------------------------------- |
| [Customer brief](guidance_docs/customer-brief.md)               | The problem, scope and desired outcomes.                        |
| [Project milestone calendar](guidance_docs/calendar.md)         | The schedule of project phases, reviews and final presentation. |
| [Technical constraints](guidance_docs/technical-constraints.md) | Required capabilities and quality expectations.                 |
| [Data Sources Pack](guidance_docs/data-sources.md)              | Download links, field definitions and inflation guidance.       |
| [Ways of working](guidance_docs/ways-of-working.md)             | Planning, collaboration, review and the Definition of Done.     |
| [Discovery review](guidance_docs/discovery-review.md)           | Preparing and presenting your initial proposal.                 |
| [Evidence checklist](guidance_docs/evidence-checklist.md)       | Evidence to retain throughout the project.                      |
| [Retrospective](guidance_docs/retrospective.md)                 | A discussion guide and template for team reflection.            |
| [Showcase brief](guidance_docs/showcase.md)                     | Preparing the final presentation and demonstration.             |
| [Abbreviations](guidance_docs/abbreviations.md)                 | Project terminology.                                            |

## Set up your development environment

For data acquisition you need Git and Python 3.11 or later with `pip` and `venv`. The pipeline was tested with Python 3.12.10. PostgreSQL is part of the wider project. Follow your training environment's approved installation process and raise any access or installation blockers early.

Clone this repository, then open a terminal in the repository root. Create a virtual environment:

```sh
python3 -m venv .venv
```

Activate it on macOS or Linux:

```sh
source .venv/bin/activate
```

On Windows PowerShell, create and activate it with:

```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
```

Select this virtual environment as your editor's Python interpreter. Install the acquisition and test dependencies from [requirements.txt](requirements.txt).

```sh
python -m pip install -r requirements.txt
```

Use a dedicated local PostgreSQL database named `property_capstone_dev`. Copy `.env.example` to the Git-ignored `.env` and enter the local login and password using your editor. Follow the [team setup guide](docs/team_setup.md) for verification, schema setup and live tests.

## Local data

Follow the [Data Sources Pack](guidance_docs/data-sources.md) for downloads and source-recording guidance. Keep your team's data notes in [data/README.md](data/README.md).

Place downloaded datasets in [data/raw/](data/raw/README.md). Its contents are ignored by Git except for the directory README; each teammate will need to obtain their own local copies.

## Download and test

Run these commands from the repository root with the virtual environment activated.

| Command | What it does |
| --- | --- |
| `python -m src.ingest` | Downloads 2025 property data, the full CPIH L522 series and the May 2026 postcode directory. |
| `python -m src.ingest --year 2010` | Downloads the published property file or files for one year. |
| `python -m src.ingest --all` | Downloads every listed property year from 1995 onward plus both ONS datasets. The full history requires several gigabytes. |
| `python -m pytest -q` | Runs the automated tests with simulated network responses. |

The downloader reports progress in the terminal and retries temporary failures up to three attempts per file. It writes each download to a temporary file, validates the transfer and format, and then moves it to its final filename. A failed run exits with a nonzero status. Rerun the same command to reuse verified files and pick up the remaining work. One process at a time can write to the raw directory.

The [data notes](data/README.md) explain the manifest, file locations and source limitations.

## Acquire and profile historical property files

For database loading, the [historical ingestion guide](docs/historical_ingestion.md) shows how to verify and commit one year at a time. Use `python -m src.load_history --all --verify` to reconcile previously committed years. The [read-only SQL script](sql/dql/verify_history.sql) provides corresponding DBeaver checks.

## Query the analytical layer

Run `python -m src.analytics` to deploy the approved reporting views and `python -m src.analytics --cache-national` to build or refresh the small national cache. The [analytical layer guide](docs/analytical_layer.md) explains the view grains and DBeaver workflow. See the [reporting policy](docs/reporting_population.md), [inflation methodology](docs/inflation_methodology.md), [validation results](docs/analytics_validation_report.md), and [SQL exercises](docs/sql_learning.md).

## Reproduce the business analysis

Start with the [business insights report](docs/business_insights.md) and the [requirements traceability matrix](docs/business_requirements_traceability.md). The report links to the read-only SQL, compact exports, validation checks and the proposed dashboard MVP.

Use `python -m src.historical assess`, then `python -m src.historical download` and `python -m src.historical profile` for the selected 1995–2025 reporting years. The assessor records storage and a source selection. The downloader obtains the selected property CSVs and reuses the 2025 file. The profiler produces aggregate results without writing database rows. See the [acquisition guide](docs/historical_data_acquisition.md), [snapshot policy](docs/source_snapshot_policy.md), [historical profile](docs/historical_data_profile.md) and [full-scale ingestion plan](docs/full_scale_ingestion_plan.md).

## Profile the local snapshots

Run `python -m src.profile` after the initial download. The profiler verifies the acquisition manifest and prints aggregate JSON to the terminal. It reads the postcode CSV from the ZIP and uses the standard library alongside the existing project dependencies. Use `python -m pytest -q` to run the acquisition and profiling tests.

The entry point and reusable profiling functions are in [src/profile.py](src/profile.py). The focused tests are in [tests/test_profile.py](tests/test_profile.py).

- [Profiling report](docs/data_profiling_report.md) records measured coverage, distributions and reproducibility.
- [Data dictionary](docs/data_dictionary.md) lists the source meanings, measured blanks and recommended types.
- [Data quality report](docs/data_quality_report.md) ranks findings by impact and proposes responses.
- [Dataset relationships](docs/dataset_relationships.md) records postcode and CPIH join coverage and expected row counts.

## PostgreSQL design and setup

For the dedicated local database, copy [.env.example](.env.example) to `.env` if it does not already exist. Enter your local PostgreSQL username and password in `.env` using your editor. If a password includes spaces, `#`, or leading or trailing whitespace, quote it. Keep the password in that local file and out of terminal commands and chat. Git ignores `.env`. Existing environment variables take precedence.

```powershell
python -m pip install -r requirements.txt
python -m src.database
python -m src.database --setup
python -m pytest -q
```

The first database command checks the connection and prints the confirmed database and server version. Use `--setup` only with approval to apply the six DDL scripts to the dedicated `property_capstone_dev` database. It checks the catalog and runs synthetic checks in a savepoint that is rolled back. Running it again verifies the existing project objects without replaying creation scripts.

With the schema created and the three initial datasets present, run `python -m src.load` to populate staging and core in the dedicated database. Run it again to verify the same snapshots without inserting duplicates. See the [ingestion guide](docs/data_ingestion.md), [cleaning rules](docs/data_cleaning.md) and [measured validation](docs/data_validation_report.md).

The [database design](docs/database_design.md) explains the design decisions and how to create a development database in DBeaver. The [architecture](docs/architecture.md) shows the data flow, and the [data model](docs/data_model.md) documents tables and keys. Follow the [DDL execution order](sql/ddl/README.md) for a fresh development database.

### Acquisition files

| File | Purpose |
| --- | --- |
| [src/config.py](src/config.py) | Defines source URLs and raw file paths. |
| [src/ingest.py](src/ingest.py) | Selects datasets, streams and validates downloads, extracts the ZIP, and updates the manifest. |
| [tests/test_ingest.py](tests/test_ingest.py) | Tests download and recovery behaviour using small simulated responses. |
| [pytest.ini](pytest.ini) | Limits default test discovery to `tests/`, so pytest skips local data folders. |
| [requirements.txt](requirements.txt) | Lists the HTTP, file locking and test dependencies. |
| [.gitignore](.gitignore) | Protects local datasets, environments and configuration files from accidental staging. |
| [data/README.md](data/README.md) | Records source and release details, paths and acquisition limitations. |
| [README.md](README.md) | Provides setup, usage and test instructions. |

## Repository guide

| Location                                           | Intended use                                                                                                                                                                                                                                |
| -------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| [src/](src/README.md)                              | Suggested Python modules for ingestion, cleaning, database access, inflation calculations, analysis and the application entry point. Rename, add or remove modules as needed; `menu.py` does not require you to choose a console interface. |
| [data/](data/README.md)                            | Notes about sources, file structures and how to obtain the data.                                                                                                                                                                            |
| [sql/ddl/](sql/ddl/README.md)                      | SQL that defines or changes the database structure, including tables, constraints and indexes.                                                                                                                                              |
| [sql/dql/](sql/dql/README.md)                      | SQL queries supporting the product and analysis.                                                                                                                                                                                            |
| [sql/dml/](sql/dml/README.md)                      | SQL that adds, updates or removes data, such as `INSERT`, `UPDATE` and `DELETE`.                                                                                                                                                            |
| [docs/architecture.md](docs/architecture.md)       | How the main components connect and how data moves from source to results.                                                                                                                                                                  |
| [docs/database_design.md](docs/database_design.md) | Database design and a schema or entity relationship diagram.                                                                                                                                                                                |
| [docs/data_dictionary.md](docs/data_dictionary.md) | Field descriptions, types and constraints.                                                                                                                                                                                                  |
| [requirements.txt](requirements.txt)               | The dependencies needed to reproduce your environment.                                                                                                                                                                                      |

Add a `tests/` directory as you implement behaviour; follow the testing expectations in the [technical constraints](guidance_docs/technical-constraints.md) and [evidence checklist](guidance_docs/evidence-checklist.md).

## Keep this README up to date

As your solution develops, replace setup placeholders with verified commands for setting up the database, loading data, running the product and running tests. Use the [engineering and reproducibility checklist](guidance_docs/evidence-checklist.md#engineering-and-reproducibility) to check coverage, and have a teammate follow the instructions from a fresh clone.
