# Annual postcode exploration

The previous postcode selector read the bounded business-analysis export. That export contains all observed area keys at its two chosen comparison periods, district and sector ranking extremes, and a Cardiff example. It does not contain an annual history. LS is an **area**. Choose **LS → LS1 → LS1 1** to see a sector series, or enter the sector in **Find postcode**. LS includes locations outside the Leeds administrative boundary. Use the area and district totals in the dropdowns to move up a level.

Search accepts case and extra whitespace. A compact identifier can be ambiguous. For example, LS11 and LS1 1 are different observed keys. The dashboard offers both when applicable and prefers the spelling that matches what you typed. Options come from observed sales in the validated release. Select any years from 1995–2025, Category A or Categories A and B, and a price basis. Downloads include both price bases, means, medians, counts and year-on-year price changes.

Missing years have no price or count observation. The dashboard lists those years and breaks the price line at each gap. Year-on-year growth requires a consecutive observed prior year, even if the prior year is outside the display range. Endpoint growth requires observations in both chosen years. A year with fewer than 30 transactions triggers a sample-size warning. Unknown postcode sales have their own area option and no district or sector. Geography remains based on the approved May 2026 directory. Earlier published endpoint benchmarks remain available in an expander.

## Serving and refresh

The release catalogue already pins the selected transaction snapshots, ONSPD/CPIH reference and national cache. The postcode materialized view records that same signature through a small companion view. Every postcode read validates the signature inside the same read-only database transaction as its parameterised query. The dashboard reader receives SELECT on these two additional objects. Access to transaction facts stays restricted.

PostgreSQL calculates annual means and medians from the eligible sales at each requested reporting level during refresh. A PostgreSQL materialized view stores that result on disk and can be indexed. The unique index covers level, area, district, sector, population and year. An indexed aggregate table could give similar lookup latency, but would require explicit staging and replacement logic. A direct parameterised transaction query works as an independent check, but the current postcode key is derived through joins and applies a percentile sort. Re-running that work on each interaction would increase latency. Application caching can avoid repeated small lookups, but introduces a second set of invalidation rules. The app uses the database index and always checks the release marker.

Run the following once for a new database or after refreshing the reviewed national release. Use the local administrator for this explicit operation. It checks for 25 GiB free on the PostgreSQL volume, caps temporary files per process, and refreshes in one transaction. It reconciles every area total including unknown geography against the national cache for each year and population before publishing. Regular dashboard navigation never starts a refresh.

```powershell
.\.venv\tools\python.exe -m src.postcode_analysis --refresh
```

The full refresh can take several minutes. PostgreSQL retains the previous committed version if the refresh fails. During a successful refresh, the postcode serving objects can be locked until the transaction commits. Plan refreshes while the dashboard is idle. The release marker follows the existing provenance contract and assumes registered inputs remain immutable.
