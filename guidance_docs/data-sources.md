# Data Sources Pack

Use these sources to begin investigating the [customer brief](customer-brief.md). Download data from the publishers using the links below, and record the release and download details for anything you use.

## Property transactions — HM Land Registry

- [Price Paid Data downloads](https://www.gov.uk/government/statistical-data-sets/price-paid-data-downloads) — follow **Single file** for the complete dataset or **Yearly file** for smaller downloads.
- [About the data and field definitions](https://www.gov.uk/guidance/about-the-price-paid-data) — explains the columns, category codes and exclusions.

The data covers sale prices, dates, property types and addresses in England and Wales from 1995 onwards. Start discovery with a yearly file or smaller sample. Recent records may be added or revised.

The complete dataset exceeds 5 GB and 31 million rows, making it unsuitable for Excel. For initial exploration, use [Microsoft Power BI Desktop](https://www.microsoft.com/en-us/download/details.aspx?id=58494), or work with a smaller extract. For the main analysis, choose a workflow that can handle the full dataset.

## Inflation — ONS CPIH

- [CPIH all-items index, series L522](https://www.ons.gov.uk/economy/inflationandpriceindices/timeseries/l522/mm23) — use **Download full time series** to obtain CSV or Excel data.

Use the monthly index values, including March 2026, to express historical sale prices in the common price basis required by the brief. The download also contains annual and quarterly entries, so filter by the period label and use the monthly observations consistently.

L522 is an index with a published base of 2015 = 100. To rebase it so that March 2026 = 100, divide each monthly value by 1.408 (the March 2026 value, 140.8, divided by 100). For a sale in a given month, calculate the March 2026 price equivalent as:

`adjusted price = sale price × 100 ÷ rebased index for the sale month`

Equivalently, using the original L522 values:

`adjusted price = sale price × 140.8 ÷ original index for the sale month`

Store the monthly index in a structured lookup so it can be joined to the property transactions by transaction month. Check how the series treats revisions and missing observations before using it in the final analysis.

## Geography — ONS Postcode Directory

- [ONS Postcode Directory, May 2026 release](https://www.data.gov.uk/dataset/d416ce0f-8c63-4ab8-9a43-2908242391a3/ons-postcode-directory-may-2026) — follow the **ArcGIS Hub Dataset** link to the download.
- [ONS Open Geography Portal](https://geoportal.statistics.gov.uk/) — find other releases and supporting geography code/name lookups by searching for **ONS Postcode Directory**.

The directory links current and terminated UK postcodes to geographical areas. Download the CSV data and accompanying user guide. Investigate the country and region fields to keep the analysis within England and Wales, and document the geography level used in the product. Historical postcodes are linked to current geography, so consider what that means for comparisons over time.

For additional background on UK postcode structure, see [Doogal's UK postcode guide](https://www.doogal.co.uk/UKPostcodes). This is not an official source, so use it for orientation and verify important definitions against the ONS documentation.

## Optional extension — Energy Performance Certificates

- [Get energy performance of buildings data](https://get-energy-performance-data.communities.gov.uk/data-access-options) — domestic EPC data for England and Wales, with bulk CSV downloads and API guidance. Bulk downloads require GOV.UK One Login.

Use EPC data only if enrichment is in your agreed scope. Check coverage and postcode matching first; it is not needed for core analysis.

## Keep a record

Record the source URL, release or version, and download date for each dataset you use, together with its coverage, transformations and any required attribution. Keep large source files outside Git. Add further sources to this pack only when they are agreed with the sponsors.

Links checked: 8 September 2026.
