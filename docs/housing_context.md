# Buying tools and official housing context

The buying tools use the existing approved 1995–2025 property release. Official context adds separate published statistics. Neither the dashboard nor a filter change downloads or rebuilds data.

## Prepare an existing database

Install `requirements.txt`, including `openpyxl` for the ONS Excel workbooks. With the complete release already registered, run from the repository root:

```sh
.venv/bin/python -m src.buyer_tools
.venv/bin/python -m src.housing_context --refresh
```

The first command installs three narrowly granted functions and a release marker: budget summaries, recent comparable sales and selected-home details. The reader receives no direct staging or fact-table access. Queries use bound values, an indexed district/sector/full-postcode boundary, a read-only snapshot and a five-second timeout. A broad or slow request should use a smaller postcode scope or fewer years.

Budget quartiles are calculated from individual integer-pound prices using exact numeric interpolation. The overall median is never an average of yearly medians. A price equal to the budget is included. New-build and tenure groups retain unknown classifications and their supporting counts. `LS1` here means the exact district; the separate Find a home prefix search still includes `LS10`–`LS19`.

Comparable records share the subject's latest unambiguous residential property type and exact postcode district. Each complete recorded address supplies its latest eligible sale in the chosen window. The subject's own address is excluded, including its unit; conflicting prices on a candidate's latest eligible date are excluded. These are transparent matching rules, not a model of size, condition or distance.

## Official source definitions

| Source | Prepared observations | Meaning |
| --- | --- | --- |
| [ONS house price to workplace-based earnings](https://www.ons.gov.uk/peoplepopulationandcommunity/housing/datasets/ratioofhousepricetoworkplacebasedearningslowerquartileandmedian/current) | Country, region and local-authority prices, earnings and published ratios through 2025 | Median residential prices for the year ending September and gross annual full-time individual employee earnings measured in April. These earnings are not household income. |
| [ONS Price Index of Private Rents](https://www.ons.gov.uk/economy/inflationandpriceindices/datasets/priceindexofprivaterentsukmonthlypricestatistics) | December rental snapshots and a separately dated latest snapshot; property-type and bedroom breakdowns where published | A local-area benchmark covering new and existing tenancies. It does not value the rent of a selected house. The page selects evidence from the chosen year. |
| [HM Land Registry UK HPI, October 2026 edition](https://www.gov.uk/government/statistical-data-sets/uk-house-price-index-data-downloads-october-2026) | Annual mean index for complete years with all twelve monthly values, through 2025 | Official mix-adjusted price movement, rather than a transaction-price median. The country comparison rebases both series at a shared observed year and shows the project's Category A country medians as separate markers. |

The initial prepared context contains 9,570 affordability, 3,948 rent and 12,148 annual HPI observations. Raw downloads stay in Git-ignored `.local/housing_sources/`. The Git-ignored `data/historical/business_analysis/housing_context.json` records URLs, publication and download dates, source sizes and SHA-256 fingerprints, plus the parsed-content fingerprint and sales-release signature. Suppressed or unreliable source cells remain unavailable. Exact geography codes are joined; an obsolete or missing code is not silently replaced with another authority.

The rent and HPI files name the December 2026 publication editions. The affordability download uses the publisher's `current` URL, so a later explicit refresh can retrieve revised bytes. Its recorded source fingerprint identifies what was actually used. Preserve the matching cache and raw source evidence to reproduce an earlier presentation. Refreshing core sale inputs also requires reinstalling the buyer tools and rebuilding or restoring their matching context cache.

The dashboard's 5% initial mortgage interest rate is an editable scenario assumption. It is not a fetched current quote. The repayment formula handles zero interest and full deposits, includes repayment of principal, and excludes fees, insurance and other ownership costs. The Bank of England download endpoint was unavailable during setup, so no benchmark rate was substituted.

## Optional EPC enrichment

[Government EPC bulk downloads](https://get-energy-performance-data.communities.gov.uk/) require GOV.UK One Login. No local EPC CSV was available during this setup. The import and matching feature is implemented and tested; actual measurements remain unavailable until an authorised domestic CSV is provided.

```sh
.venv/bin/python -m src.epc_data --import-csv /path/to/certificates.csv
```

Use a CSV with `POSTCODE`, `ADDRESS1`–`ADDRESS3` or `ADDRESS`, `INSPECTION_DATE`, `TOTAL_FLOOR_AREA` and optionally `CURRENT_ENERGY_RATING` and `LMK_KEY`. The importer streams rows into an indexed SQLite file in the ignored business-analysis directory. It records source provenance and unusable/duplicate counts, then atomically replaces the old index only after a successful import. Keep source files with the release evidence; do not commit certificate downloads.

A match requires the exact normalised full postcode and recorded address, including the flat/unit. The latest matching inspection must be on or before the recorded sale date. Conflicting measurements on that date leave the match unavailable. Conflicting copies of the same certificate ID fail the import and preserve the old index. Blank or malformed inspection dates and nonpositive floor areas are not usable. Conservative matching can miss address variations; a match does not establish that the home was unchanged after inspection. EPC coverage begins in 2008 and cannot supply contemporaneous measurements for every historical sale.

## Learning exercises

Read `buyer_tools.py` with `sql/ddl/buyer_tools.sql` to follow indexed filters and exact percentiles. Read `housing_context.py` to see source downloads, spreadsheet parsing, joins by geography/year and missing-value handling. Read `epc_data.py` for streaming imports, temporal address matching and atomic publication. The small synthetic tests let you change a budget boundary, flat number, certificate date or suppressed earnings cell and predict the result before running a full build.
