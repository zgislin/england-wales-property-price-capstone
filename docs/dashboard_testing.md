# Dashboard testing and validation

From the repository root, run the standard suite with `python -m pytest -q`. To include the live PostgreSQL checks and print app timings, run the following in PowerShell from an activated project environment. The unique temporary directory also avoids existing Windows pytest cache permission issues.

```powershell
$env:CAPSTONE_TEST_DB = '1'
$env:CAPSTONE_TEST_DASHBOARD = '1'
$capstoneTestTemp = Join-Path $env:TEMP ('capstone-dashboard-pytest-' + [guid]::NewGuid().ToString('N'))
python -m pytest -q -s -p no:cacheprovider --basetemp $capstoneTestTemp
```

The final executive layout run on 2 December 2026 passed **53 tests** in 13.48 seconds. This includes the 45 pipeline and database tests and eight dashboard tests. The live test also checks Select All, Clear All, endpoint coverage labels and low-volume warnings. A chart test verifies that endpoint-only charts render separate points while annual charts connect observed years. Run the app test alone with the same environment variables and add `tests/test_dashboard.py -k live_pages` to the command.

Tests cover year and population rules, decimal growth and currency rendering, chart data and empty selections, the low-volume threshold, connection errors, cache isolation and invalidation, and live page navigation against the PostgreSQL release. The app server returned HTTP 200 on loopback, passed its health check, and delivered all seven national metric elements over its WebSocket. Page and filter assertions ran in Streamlit AppTest. Browser rendering and accessibility were outside the automated measurements.

## Data checks

- All 62 live national rows matched the verified business export. The existing validator reported zero differences for annual counts, independently checked endpoint medians, quality totals, growth calculations and supported reporting scope.
- Category A nominal median rose from **£54,950** to **£299,999** between 1995 and 2025. The real median moved from **£115,304.92** to **£304,103.67**, up **163.74%**. Combined-category real growth was **153.13%**.
- Real median growth ranged from **102.81%** in North East to **253.36%** in London over the full period. All nine English regions and Wales declined between 2021 and 2025, as did **104 of 105** eligible postcode areas.
- Terraced real median growth was **171.44%**. The detached real median rose by **£246,773.99**.
- The verified release contained **31,258,759** sales, **100%** monthly CPIH coverage and **99.834853%** postcode matching. The March 2026 CPIH index was **140.8**. There were **50,246** missing and **1,377** unmatched postcodes.

The first test attempt encountered Windows Application Control when importing Pandas 3.1.2. Installing compatible Pandas 2.3.3 resolved it. The default pytest temporary directory also returned access denied, so the passing run used a new directory as shown above. [Measured performance](dashboard_performance.md)
