# Reading the source code

Each module has one part of the data pipeline to look after. Read its opening docstring first, then follow the functions called by its `main()` entry point. Commands such as `python -m src.ingest` run those entry points from the repository root.

## Suggested order

| Stage | Modules | The question to ask while reading |
| --- | --- | --- |
| Define the inputs | `config.py` | Which publisher, file and reporting release are we using? |
| Acquire and inspect | `ingest.py`, `profile.py` | Are these complete, valid files, and what quality issues do they contain? |
| Connect and clean | `database.py`, `clean.py` | Which database is safe to write to, and how do raw strings become validated values? |
| Load the base data | `load.py` | How do `COPY`, joins and reconciliation move rows from staging into facts and dimensions? |
| Expand the history | `historical.py`, `historical_profile.py`, `load_history.py` | How can a large build freeze its inputs, stay within memory limits and resume after interruption? |
| Audit the load | `history_audit.py` | Do independent database queries agree with measurements of the raw files? |
| Build the analysis | `analytics.py`, `analytics_audit.py`, `analysis.py`, `business_validation.py` | How are counts, medians, inflation adjustments and growth checked at their proper grain? |
| Register a release | `dashboard_data.py` | How can the app refuse reports that no longer match the approved database and files? |
| Serve focused queries | `postcode_analysis.py`, `property_sales.py`, `property_rankings.py`, `market_map.py` | Which work should be precomputed, and which indexed queries can run on demand? |
| Display the results | `dashboard_charts.py`, `rankings_view.py`, then the root `dashboard.py` | How do filters, missing observations and exact calculations become honest charts and labels? |

The actual table definitions and queries are in [`../sql/`](../sql/). The build sequence is in [`../scripts/build_dashboard_release.py`](../scripts/build_dashboard_release.py). Read the matching file under [`../tests/`](../tests/) alongside each module to see its expected behavior on a small example.

## Conventions used in this project

- **A row has a grain.** A fact is one source transaction; an annual summary is one year and reporting group. Keep that grain in mind before adding counts or comparing prices.
- **Raw data is evidence.** Source files stay unchanged. A manifest records their fingerprints, and the loaders check that those bytes still match the selected release.
- **A transaction is a unit of work.** PostgreSQL commits a complete load or year together. An error rolls that work back rather than leaving a partial year to repair manually.
- **Iteration saves memory.** Generators and `COPY` let large inputs flow through the program. Historical duplicate checks put bounded buckets on disk instead of retaining every record in RAM.
- **Decimal values carry business calculations.** Plotting helpers convert values to floats at the display boundary. They do not change how the source medians or audited growth are calculated.
- **The dashboard reads a release.** Compact JSON exports and materialized views make interactive requests small. Checksums and database identities help detect stale or mixed outputs.
- **A home is a recorded address identity.** `property_rankings.py` groups a full postcode, house, unit and street; changing that address can split a home's history. Its maintenance SQL produces small top-ten candidates, and `rankings_view.py` formats the verified cache without scanning sales on each click.
- **Queries have narrow permissions.** Administrator commands prepare data. The dashboard uses a separate reader account and bound values, including for postcode searches.

`main.py`, `menu.py` and `inflation.py` are currently empty legacy files. They are not pipeline entry points. Inflation cleaning is implemented in `clean.py`; use the named module commands in the setup guides.

Start with `python -m pytest -q` to run the fixture-based checks. A full download or database rebuild is a separate operation; follow the [team setup guide](../docs/team_setup.md) when you are ready for it.
