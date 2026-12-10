# Historical source snapshot policy

The brief asks for change since 1995 and leaves comparison periods for sponsor agreement. The initial window is **1995–2025 inclusive**, the complete calendar years at acquisition on 1 December 2026. March 2026 is the CPIH price basis. The provisional 2026 property file stays outside this window and can be considered separately with a distinct coverage label. [Customer brief](../guidance_docs/customer-brief.md)

| Coverage | Selected representation |
| --- | --- |
| 1995–2012 | One whole annual CSV per year from the official archived catalogue. |
| 2013–2017 | Parts 1 and 2 per year from the official archive. |
| 2018–2022 | One whole annual CSV per year from the official yearly catalogue. |
| 2023 | Both parts. The publisher lists its complete link at the same stated size as part 1, so use the explicitly labeled pair. |
| 2024–2025 | One whole annual CSV per year. Reuse the verified 2025 snapshot already loaded locally. |

The selection excludes the all-years file, TXT alternatives, monthly change-only files and the partial current year. A whole file and its split parts can overlap. The validator rejects a mix, a missing part, a repeated filename or a coverage gap. The downloader records the exact official links in `data/historical/selection.json`. [HM Land Registry yearly downloads](https://www.gov.uk/government/statistical-data-sets/price-paid-data-yearly-file) · [Official 1995–2017 archive](https://www.data.gov.uk/dataset/314f77b3-e702-4545-8bcb-9ef8262ea0fd/archived-price-paid-data-1995-to-2017)

A snapshot identifies the exact bytes from one logical file. Preserve the manifest checksum for each input. The archived and current catalogues represent different publication vintages. HM Land Registry says yearly files are based on transaction dates and reflect publisher corrections and later registrations. Some archived URLs use the published HTTP S3 website endpoint. The local SHA-256 identifies the received bytes and detects subsequent changes. It provides no independent authentication of the original transfer. [HM Land Registry publication and record guidance](https://www.gov.uk/guidance/about-the-price-paid-data)

Monthly change-only feeds use A for additions, C for changes and D for deletions. Reclassification can replace a publisher UUID. Preserve statuses, identifiers, file checksums and source row numbers. The combination of file ID and record number identifies a row within one snapshot. A reordered file is a different snapshot. Shared UUIDs and identical non-ID payloads are evidence to investigate. Equal payloads can describe separate transactions.

Freeze the reporting selection by year and checksum. For a future revision, keep the old bytes under a versioned location, verify the whole replacement or both replacement parts, and switch the approved year selection together after reconciliation. Reports should use one approved bundle per year. Historical profiling keeps all selected rows. The [historical loader](historical_ingestion.md) uses that frozen selection and reuses the original reference snapshots.
