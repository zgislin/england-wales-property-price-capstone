# Dashboard architecture

Streamlit turns Python calls into controls and pages in the browser. When someone switches a filter, Streamlit reruns the page script with the new selection. The application checks the release, selects rows at the requested grain, and sends Plotly the coordinates and hover labels for the requested chart.

| File | Responsibility |
| --- | --- |
| `dashboard.py` | Navigation, page controls, loading and error messages, charts, formatted metrics and CSV downloads. |
| `src/dashboard_data.py` | Reuse the PostgreSQL connection, read and verify the live snapshot and national cache, register existing exports and cache decoded evidence. |
| `src/dashboard_charts.py` | Validate reporting selections, calculate endpoint comparisons using the existing decimal rounding rule, and prepare chart coordinates in Pandas. |
| `src/property_rankings.py`, `sql/dql/property_rankings.sql` | Prepare four full-history residential rankings in an administrator maintenance job, then validate the compact cache against the active release. |
| `src/rankings_view.py` | Display the selected population's cached top-ten rows and matching CSV downloads. |
| `src/database.py` | Existing local connection and target verification. |
| `src/analysis.py`, `src/business_validation.py`, `sql/dql/business_*.sql` | Existing read-only queries, aggregate export and verification workflow. |
| `.streamlit/config.toml` | Local-only binding, theme and disabled usage statistics. |
| `requirements.txt` | Adds only the three Python libraries needed by the dashboard. |
| `tests/test_dashboard.py` | Unit, mock and live Streamlit tests. |
| `data/historical/business_analysis/dashboard_release.json` | Generated, Git-ignored record of the verified live signature, export checksums and timestamps. |
| `data/historical/business_analysis/property_rankings.json` | Generated, Git-ignored ranking lists, supporting counts, scope definition and separate release signature. |
| `README.md`, `docs/dashboard_*.md`, `docs/team_setup.md` | Launch, architecture, user guide, performance, testing and teammate setup. |

## Serving decisions

The application uses one short read-only, repeatable-read transaction per rerun. Psycopg reads the national materialized view, source-file identities and CPIH release. The national query returns 62 aggregate rows with exact medians. The other pages use validated compact JSON siblings of the existing CSV exports. Streamlit caches parsing by exact file contents, while checking the live signature and file checksums on every rerun. Filter input stays in Python and never becomes SQL text.

An ordinary view would compute medians from transactions on demand. The postcode page uses a separately refreshed, indexed materialized view across all observed postcode levels. The existing compact postcode export remains available as published benchmark evidence. Each median comes from transactions at the grain shown. Summing counts is valid across disjoint categories or years. Using an average of subgroup medians as an overall median is invalid. [Postcode refresh and measured performance](postcode_exploration.md)

**Top 10 rankings** reads a separate compact JSON cache for Category A or Categories A and B combined across 1995–2025. Its maintenance query groups complete recorded addresses and prepares the four lists before publication. The loader checks the cache's source-release signature, scope and content fingerprint when the page opens. It never refreshes the rankings during a dashboard rerun. The core release check does not validate this additional cache, so restore packages need to include it or schedule its administrator refresh. [Ranking query and reasoning](../sql/dql/README.md)

## Release and refresh

1. If the team changes a selected snapshot, the source data or CPIH/geography methodology, finish the relevant validation first. Follow the analytical-layer procedures for refreshing the national materialized view and recomputing the audit and applicable profile evidence. Reconcile the released population and cutoff. The current release command expects the existing complete-year historical plan.
2. Rerun the existing aggregate SQL in controlled batch jobs using `python -m src.analysis national quality postcode check_national check_median region country_type`, followed by `python -m src.analysis country_type_growth` and `python -m src.business_validation`. The country/type growth query consumes the country/type export. Large exports may take minutes. Keep the dashboard stopped while replacing the release.
3. After confirming the outputs were computed for the intended source selection, run `python -m src.dashboard_data --publish-existing`. It checks the live source selection against the historical plan and manifest, compares all national rows, validates the export suite with the existing profile and checks the audit count and CPIH. It stores SHA-256 fingerprints and timestamps.
4. Run `python -m src.postcode_analysis --refresh` to rebuild the postcode materialized view against that approved release.
5. Run `python -m src.property_rankings --refresh` to prepare the separately pinned full-history ranking cache. For a restore, copying its matching `property_rankings.json` is sufficient; missing or stale copies need this maintenance build.
6. Launch the dashboard and run the live checks in the testing guide.

The first registration uses existing verified exports. The original exports have no embedded source fingerprint or generation identifier, so registration relies on operator review of their provenance. File timestamps are local modification times. Once registered, changed exports, different source checksums, or changed returned national values cause the app to stop serving that release. In-place changes to reviewed facts or reference rows under the same identifiers, without refreshing aggregates, are outside this check. Treat registered source versions as immutable and trigger the documented refresh for corrections. A future shared release process can generate provenance with the exports in one database snapshot.
