# Analytical layer validation

Measured against `property_capstone_dev` on PostgreSQL 19.0 with the 37 selected 1995–2025 property snapshots and the pinned May 2026 ONSPD and 18 November 2026 CPIH releases.

| Check | Measured result |
| --- | ---: |
| Complete years and approved property files | 31 years, 37 files |
| Complete-period transactions retained by the foundational view | 31,258,759 |
| Provisional 2026 transactions | 0, no registered snapshot |
| Sale-month CPIH matched | 31,258,759 |
| Distinct March 2026 reference values | 1, index 140.8 |
| Category B transactions | 1,798,134 |
| Missing postcode / unmatched nonblank postcode | 50,246 / 1,377 |
| Missing country name | 51,623 |
| 2025 worked example | £635,000 / 138.0 × 140.8 = £647,884.06 |
| 2025 Category A national count / nominal median / real median | 831,521 / £299,999 / £304,103.67 |
| 2025 combined national count / nominal median / real median | 1,004,363 / £285,000 / £291,865.62 |
| 2025 Category A regional and sector totals | 831,521 each |
| 2025 Category A sector groups below 30 transactions | 1,080 of 8,171 groups |

The foundational and complete-year national totals match the audited fact population. The file registry, release-specific lookup primary keys and the lookup-name primary key prevent joins from multiplying rows. The 51,623 unresolved country names equal the missing and unmatched postcode counts combined.

For Category A and the 1995–2025 endpoints, London ranked first among resolved regions at **253.3613% real median growth**. This compares endpoint medians assigned to May 2026 geography. It does not measure price changes for the same individual properties or establish historical boundary consistency.

**39 automated tests passed** with `CAPSTONE_TEST_DB=1`, including live checks for null and zero CPIH, the exact worked example, separate category populations, a half-penny median, growth across a year gap, and exclusion of overlapping or incomplete file bundles. A provisional-year fixture was eligible as a snapshot but suppressed from year-on-year growth. Tests use temporary tables where fixture data is needed. The production audit recorded no discrepancies. Additional live checks reconciled the country, property type, area and district rollups to 831,521 Category A sales each, and matched the 2025 postcode exceptions to the annual quality view.

Run the [read-only verification script](../sql/dql/verify_analytics.sql) in DBeaver or `python -m src.analytics_audit` for timed results. The [performance report](database_performance.md) records benchmark plans and timings.

The national cache contains 62 year/population rows and reconciles to 31,258,759 complete-year transactions when restricted to population ALL. Its 2025 counts and both medians match the measured ordinary view. Refresh the cache after updating the approved source selection.
