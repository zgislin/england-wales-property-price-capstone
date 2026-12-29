# Dashboard testing and validation

The clickable-home update passed **214 tests with live checks enabled**. The prefix-search journey now clicks an address directly and compares its displayed postcode median/count with the exact selected-postcode sales. Small fixtures check separate flats, exact even-sized medians and older observation years. The main address buttons and dated median cards were also checked in the browser.

The buying-tools release passed **210 tests with live PostgreSQL and dashboard checks enabled**. Coverage includes exact budget boundaries and quartiles, district/sector ambiguity, comparable flat identities, missing and conflicting sales, official source parsing and dates, EPC temporal matching and atomic imports, and repayment calculations including zero interest. The integrated live journey opens Budget explorer, Local housing context and a selected home's comparable-sales results. The budget and context pages were also checked in the browser.

Prepare the new reader functions with `python -m src.buyer_tools` and the official context cache with `python -m src.housing_context --refresh` before enabling the full live suite. EPC tests use synthetic local certificates; no real EPC CSV was available during setup. See [source definitions and import instructions](housing_context.md).

From the repository root, run the standard suite with `python -m pytest -q`. To include the live PostgreSQL checks and print app timings, run the following in PowerShell from an activated project environment. The unique temporary directory also avoids existing Windows pytest cache permission issues.

```powershell
$env:CAPSTONE_TEST_DB = '1'
$env:CAPSTONE_TEST_DASHBOARD = '1'
$capstoneTestTemp = Join-Path $env:TEMP ('capstone-dashboard-pytest-' + [guid]::NewGuid().ToString('N'))
python -m pytest -q -s -p no:cacheprovider --basetemp $capstoneTestTemp
```

The executive layout run on 2 December 2026 passed **53 tests** in 13.48 seconds. This historical result covered the 45 pipeline and database tests and eight dashboard tests available then; it predates the current home-search, market-map and top-ten additions. The live navigation test also checks Select All, Clear All, endpoint coverage labels and low-volume warnings. A chart test verifies that endpoint-only charts render separate points while annual charts connect observed years. Run the app test alone with the same environment variables and add `tests/test_dashboard.py -k live_pages` to the command.

Tests cover year and population rules, decimal growth and currency rendering, chart data and empty selections, the low-volume threshold, connection errors, cache isolation and invalidation, and live page navigation against the PostgreSQL release. The app server returned HTTP 200 on loopback, passed its health check, and delivered all seven national metric elements over its WebSocket. Page and filter assertions ran in Streamlit AppTest. Browser rendering and accessibility were outside the automated measurements.

## Top 10 rankings checks

The full suite on 12 December 2026 passed **138 tests in 26.32 seconds**, with both live-test flags enabled. The prepared ranking cache reconciled **30,590,221 eligible residential records** across 1995–2025. The app homepage and health endpoint also returned HTTP 200 after restart.

The standard suite uses small temporary cache files and mocked display results to check release matching, missing-cache guidance, visible flat/unit identities, numeric sale counts and switching between Category A and the combined population. The opt-in SQL fixture checks the actual grouping and ranking query with synthetic sales in a read-only, rolled-back transaction. It includes excluded property types and addresses, repeated records, percentage-versus-pound ordering, tied values and ambiguous endpoint dates.

Before running the full-release dashboard checks, restore the matching `data/historical/business_analysis/property_rankings.json` with the other evidence. If it is absent or belongs to a different release, an administrator must prepare it with `python -m src.property_rankings --refresh` after the core release is registered. This is a separate maintenance build; `src.dashboard_data --check` does not create or validate the ranking cache. See [team setup](team_setup.md).

The live top-ten test compares all four displayed tables with the compact cache for both populations. It checks row counts against the cached supporting totals, the ten-row limit, complete address identities, deterministic tied order, recorded dates and positive pound-gain arithmetic. It blocks the maintenance database connection so opening the page cannot trigger a raw-sales rebuild. On macOS or Linux, run that check alone with:

```sh
CAPSTONE_TEST_DASHBOARD=1 .venv/bin/python -m pytest -q tests/test_dashboard.py -k live_top_rankings
```

The live navigation test also opens **Top 10 rankings**, so it needs the prepared cache even when the targeted top-ten test is not selected.

## Data checks

- All 62 live national rows matched the verified business export. The existing validator reported zero differences for annual counts, independently checked endpoint medians, quality totals, growth calculations and supported reporting scope.
- Category A nominal median rose from **£54,950** to **£299,999** between 1995 and 2025. The real median moved from **£115,304.92** to **£304,103.67**, up **163.74%**. Combined-category real growth was **153.13%**.
- Real median growth ranged from **102.81%** in North East to **253.36%** in London over the full period. All nine English regions and Wales declined between 2021 and 2025, as did **104 of 105** eligible postcode areas.
- Terraced real median growth was **171.44%**. The detached real median rose by **£246,773.99**.
- The verified release contained **31,258,759** sales, **100%** monthly CPIH coverage and **99.834853%** postcode matching. The March 2026 CPIH index was **140.8**. There were **50,246** missing and **1,377** unmatched postcodes.

The first test attempt encountered Windows Application Control when importing Pandas 3.1.2. Installing compatible Pandas 2.3.3 resolved it. The default pytest temporary directory also returned access denied, so the passing run used a new directory as shown above. [Measured performance](dashboard_performance.md)
