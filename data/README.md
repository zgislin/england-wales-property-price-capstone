# Data sources

Use the [Data Sources Pack](../guidance_docs/data-sources.md) for download links and source guidance. Store downloaded files in [raw/](raw/README.md), where datasets are ignored by Git.

| Dataset | Publisher listing | Release or coverage | Path under `data/raw/` |
| --- | --- | --- | --- |
| HM Land Registry Price Paid Data | [Yearly files](https://www.gov.uk/government/statistical-data-sets/price-paid-data-yearly-file), [1995–2017 archive](https://www.data.gov.uk/dataset/314f77b3-e702-4545-8bcb-9ef8262ea0fd/archived-price-paid-data-1995-to-2017) | England and Wales, 1995 onward | `price_paid/pp-YYYY.csv` or a pair of `pp-YYYY-part*.csv` files |
| ONS CPIH all-items index | [L522 series](https://www.ons.gov.uk/economy/inflationandpriceindices/timeseries/l522/mm23) | Full monthly, quarterly and annual series | `cpih/l522.csv` |
| ONS Postcode Directory | [May 2026 release](https://www.data.gov.uk/dataset/d416ce0f-8c63-4ab8-9a43-2908242391a3/ons-postcode-directory-may-2026) | May 2026 UK release, including current and terminated postcodes | `postcodes/onspd-may-2026.zip` and `postcodes/onspd-may-2026-<sha256>/` |

The generated `data/raw/manifest.json` records the exact source and resolved URLs, UTC download times, file sizes in bytes, and SHA-256 checksums. It also records checksums for extracted postcode files. A checksum is a fingerprint calculated from the file's bytes. On reruns, matching checksums allow the pipeline to reuse local files and detect changes or damage. Downloaded CSVs and the original ZIP are stored as received.

The initial download on 1 December 2026 verified the 2025 property CSV, the 18 November 2026 L522 release and the May 2026 postcode ZIP. The ZIP contains 218 files, including `Data/ONSPD_MAY_2026_UK.csv` and `User Guide/ONSPD User Guide May 2026.pdf`. All 38 property links for 1995–2026 responded successfully to header-only checks. Full-history download and file validation are pending approval.

## Notes

- The latest listed property year can be partial, and the publisher can revise transaction data. The pipeline uses both published 2023 parts because the yearly listing gives the complete link the same stated size as part 1.
- CPIH can also change at the same URL. The manifest describes the local snapshot. To obtain a fresh snapshot while keeping the previous one, move the CSV and keep a copy of its manifest entry before rerunning.
- Acquisition validation checks transfer completeness, expected format and archive integrity. Row-level quality checks and geographic filtering belong to later stages.
- The postcode release links historical postcodes to current geographies. Consult the extracted user guide for attribution and field definitions. For property data, use the attribution on the [HM Land Registry publication page](https://www.gov.uk/government/statistical-data-sets/price-paid-data-downloads).
