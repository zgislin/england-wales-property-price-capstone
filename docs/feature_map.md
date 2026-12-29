# Feature map: where to find the project code

This page is a quick navigation guide for learners and reviewers. Each row points to the place where a feature starts, the supporting code it calls, and the reason that design was chosen. Read the module's opening docstring before following individual functions.

## Start with the application

| Feature | Start here | Supporting code | Why it is designed this way |
| --- | --- | --- | --- |
| Streamlit application and navigation | [`dashboard.py`](../dashboard.py) | [`dashboard_charts.py`](../src/dashboard_charts.py), view modules in [`src/`](../src/) | The root file owns page state and layout. Smaller view modules keep business calculations separate from presentation and make each page easier to test. |
| Release safety check | [`dashboard_data.py`](../src/dashboard_data.py) | [`data/historical/`](../data/historical/) and [`docs/team_setup.md`](team_setup.md) | The dashboard refuses to serve mixed or incomplete evidence. A manifest and database signature make the displayed release reproducible. |
| Local startup | [`start_dashboard.sh`](../scripts/start_dashboard.sh) | [`stop_postgres.sh`](../scripts/stop_postgres.sh) | One launcher checks the release, starts the project database when needed and then starts Streamlit, reducing setup mistakes. |

## Data acquisition, cleaning and loading

| Feature | Code location | What to learn |
| --- | --- | --- |
| Download official files | [`src/ingest.py`](../src/ingest.py) | Streaming downloads, retries, ZIP validation and safe extraction avoid holding large files in memory. |
| Define sources and settings | [`src/config.py`](../src/config.py) | Central configuration prevents source URLs, years and database settings being duplicated across scripts. |
| Profile raw files | [`src/profile.py`](../src/profile.py) and [`src/historical_profile.py`](../src/historical_profile.py) | Profiling happens before loading so missing columns, invalid values and coverage gaps are visible evidence rather than hidden assumptions. |
| Clean and normalise values | [`src/clean.py`](../src/clean.py) | Postcodes, dates, prices and categories are normalised once, at the boundary, so later queries can rely on typed values. |
| Create database objects | [`sql/ddl/`](../sql/ddl/) | Staging, dimensions and facts are separate. Constraints and indexes express the rules that the Python code depends on. |
| Load base data | [`src/load.py`](../src/load.py) | PostgreSQL `COPY` and a staging-to-fact promotion provide fast bulk loading while keeping the received source fields auditable. |
| Load full historical data | [`src/historical.py`](../src/historical.py) and [`src/load_history.py`](../src/load_history.py) | The year-by-year design keeps transactions bounded, supports restartable work and commits a complete reporting year as one unit. |
| Build a validated release | [`scripts/build_dashboard_release.py`](../scripts/build_dashboard_release.py) | Release generation records the exact inputs and writes compact exports the dashboard can read quickly. |
| Audit imported counts | [`src/history_audit.py`](../src/history_audit.py) and [`src/analytics_audit.py`](../src/analytics_audit.py) | Independent counts compare source measurements with database results instead of trusting one implementation. |

## Dashboard features

| Dashboard feature | Main code | Supporting code and data | Design reason |
| --- | --- | --- | --- |
| National overview | [`dashboard.py`](../dashboard.py) | [`src/analytics.py`](../src/analytics.py), `data/historical/business_analysis/dashboard_release.json` | Precomputed national summaries make the first page fast and give users context before they filter. |
| Historical price trends | [`src/dashboard_charts.py`](../src/dashboard_charts.py) | Release JSON exports and CPIH values from [`src/inflation.py`](../src/inflation.py) / [`src/clean.py`](../src/clean.py) | Nominal and inflation-adjusted series are shown together so users do not mistake general price inflation for real growth. |
| Regional and property-type comparisons | [`src/regional_analysis.py`](../src/regional_analysis.py), [`src/property_type_analysis.py`](../src/property_type_analysis.py) | [`sql/dql/`](../sql/dql/) and release exports | These are grouped annual summaries, so the app avoids recalculating millions of sales for every chart interaction. |
| Find a home by postcode | [`src/home_search_view.py`](../src/home_search_view.py) | [`src/property_sales.py`](../src/property_sales.py) | Prefix matching is deliberate: `LS1` returns every postcode beginning `LS1`, while letters-only searches are rejected as too broad. Indexed, paginated queries keep the interface responsive. |
| Click a home to inspect it | [`src/home_search_view.py`](../src/home_search_view.py) | [`dashboard.py`](../dashboard.py) and [`src/property_sales.py`](../src/property_sales.py) | A full address identity (postcode, house, unit and street) is retained so the selected history cannot accidentally combine different homes. |
| Current postcode median card | [`src/property_sales.py`](../src/property_sales.py), `latest_postcode_median()` | [`src/home_search_view.py`](../src/home_search_view.py) | The card reports the latest observed full-postcode median and its year/count. It is labelled as observed evidence, not a fabricated live valuation. |
| Individual sale history | [`src/property_sales.py`](../src/property_sales.py) | [`src/home_insights.py`](../src/home_insights.py) | Sales are returned in date order and the selected address is kept separate from area-level comparisons. |
| Top ten rankings | [`src/property_rankings.py`](../src/property_rankings.py) | [`src/rankings_view.py`](../src/rankings_view.py), [`sql/ddl/12_create_ranking_cache.sql`](../sql/ddl/12_create_ranking_cache.sql) | Ranking candidates are precomputed from the full history, then rendered as charts and summaries. This keeps exact ranking logic out of the interactive page and makes the results explainable. |
| Most-traded homes | [`src/property_rankings.py`](../src/property_rankings.py) | Ranking cache and `rankings_view.py` | Homes are grouped by complete recorded address identity, avoiding false counts caused by merging units or similarly named streets. |
| Busiest postcodes | [`src/property_rankings.py`](../src/property_rankings.py) | Ranking cache | Full postcodes are counted at their natural geographic grain, making the result different from the most-traded individual homes. |
| Biggest positive price changes | [`src/property_rankings.py`](../src/property_rankings.py) | [`src/home_insights.py`](../src/home_insights.py) | The ranking uses the largest pound increase between earliest and latest recorded sales, as requested, rather than percentage growth that can exaggerate cheap homes. |
| Most expensive homes | [`src/property_rankings.py`](../src/property_rankings.py) | Ranking cache | The latest eligible sale per complete address is used, so old properties are not ranked by a price they have not achieved recently. |
| Budget explorer | [`src/buyer_tools.py`](../src/buyer_tools.py) | [`src/buyer_tools_view.py`](../src/buyer_tools_view.py), [`sql/ddl/buyer_tools.sql`](../sql/ddl/buyer_tools.sql) | Exact postcode scope, transaction-level percentiles and budget shares are calculated in bounded read-only queries. The scope is displayed so a district is not confused with one sector. |
| Recent comparable sales | [`src/buyer_tools.py`](../src/buyer_tools.py) | [`src/buyer_tools_view.py`](../src/buyer_tools_view.py) | Comparables use recent sales with the same property type and local postcode rules, making the evidence more useful than an unfiltered list of nearby transactions. |
| Mortgage and affordability scenarios | [`src/home_insights.py`](../src/home_insights.py) | [`src/buyer_tools_view.py`](../src/buyer_tools_view.py) | Observed prices are kept separate from editable assumptions such as deposit, term and interest rate. A zero-interest branch avoids a divide-by-zero error. |
| Market map | [`src/market_map.py`](../src/market_map.py) | Postcode aggregates and low-volume suppression rules | Map points are aggregated and low-volume areas are suppressed to reduce disclosure risk and avoid implying precision where few sales exist. |
| ONS housing context | [`src/housing_context.py`](../src/housing_context.py) and [`src/housing_context_view.py`](../src/housing_context_view.py) | [`docs/housing_context.md`](housing_context.md) | Affordability, rent and House Price Index observations keep their source dates and definitions instead of being silently blended with Land Registry transactions. |
| Optional EPC enrichment | [`src/epc_data.py`](../src/epc_data.py) | EPC import command and [`docs/housing_context.md`](housing_context.md) | EPC values are optional because the authorised bulk CSV may not be available. Conservative address matching leaves a value unavailable rather than inventing a match. |

## Quality, security and testing

| Concern | Code or document | Why it matters |
| --- | --- | --- |
| Fixture tests | [`tests/`](../tests/) | Small synthetic examples make edge cases understandable and run without the full 30-million-row release. |
| Live database/dashboard tests | [`docs/dashboard_testing.md`](dashboard_testing.md) | Opt-in live checks verify the prepared release without making every clone download or require the large database. |
| Bound query parameters | [`src/database.py`](../src/database.py) and query modules | User-entered postcodes and filters are passed as parameters, not concatenated into SQL. |
| Reader permissions | [`sql/dcl/dashboard_reader.sql`](../sql/dcl/dashboard_reader.sql) | The dashboard account is read-only, so an interactive page cannot change the source database. |
| Credentials and generated data | [`.gitignore`](../.gitignore), [`docs/security_review.md`](security_review.md) | Passwords, database files and generated evidence stay outside Git; only reproducible code and documentation are committed. |

## A quick review route

For a fast code review, follow this path:

1. [`README.md`](../README.md) explains the project and learning goals.
2. [`src/ingest.py`](../src/ingest.py) → [`src/clean.py`](../src/clean.py) → [`src/load.py`](../src/load.py) shows the import pipeline.
3. [`src/dashboard_data.py`](../src/dashboard_data.py) shows how the release is verified.
4. [`src/property_rankings.py`](../src/property_rankings.py) and [`src/rankings_view.py`](../src/rankings_view.py) show the Top 10 feature end to end.
5. [`src/home_search_view.py`](../src/home_search_view.py) and [`src/property_sales.py`](../src/property_sales.py) show the clickable home journey.
6. [`src/buyer_tools.py`](../src/buyer_tools.py) and [`src/buyer_tools_view.py`](../src/buyer_tools_view.py) show the budget and comparable-sales tools.
7. Read the corresponding tests beside each module to see the expected behaviour on small data.

