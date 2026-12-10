# Dashboard performance

The executive layout was retested on 2 December 2026 against the same local release. The timings below come from one Streamlit AppTest run per action and exclude browser rendering.

| Executive layout action | Elapsed |
| --- | ---: |
| First national page script run | 0.830 s |
| Switch reporting population | 0.373 s |
| Open regions and countries | 0.362 s |
| Select all regions | 0.428 s |
| Clear all regions | 0.113 s |
| Switch to the country comparison | 0.264 s |
| Open property types | 0.282 s |
| Open postcode exploration | 0.158 s |
| Switch to postcode sector | 0.161 s |
| Open data quality and methodology | 0.240 s |

Headless Edge verified all five pages at 1366×768 and 1920×1080. The default primary plots fit within both viewports. At 1366×768 the national, regional and property-type primary plots ended at pixel 711, and the postcode plot ended at pixel 744. The checks found no horizontal document overflow or clipped KPI values on the default pages.

## Initial implementation baseline

Measured on the local Windows development laptop on 2 December 2026 with Python 3.12, Streamlit 1.68.0, Plotly 6.9.0 and Pandas 2.3.3. PostgreSQL used the approved development database and existing national materialized view.

| Operation | Elapsed |
| --- | ---: |
| First national page script run | 0.584 s |
| Switch national reporting population | 0.195 s |
| Open regions and countries | 0.225 s |
| Switch to the country comparison | 0.201 s |
| Clear the selected geographic groups | 0.092 s |
| Open property types | 0.207 s |
| Open postcode exploration | 0.147 s |
| Switch postcode level to sector | 0.133 s |
| Open data quality and methodology | 0.096 s |
| Check the live release and retrieve evidence, median of eight runs | 0.064 s |
| HTTP request for the running dashboard shell | 0.096 s |
| First national render through the running server's WebSocket | 2.383 s |

Page measurements use Streamlit AppTest with live PostgreSQL and include the connection, snapshot and file checks, server-side Python and chart preparation. They exclude browser painting. The first national run clears the decoded evidence cache. Subsequent timings are one warm-session sample per action. The HTTP request returned 200 and the health endpoint returned `ok`. The separate WebSocket measurement includes the first connection to the running server and receiving the full page payload with seven metric elements.

The existing national cache is 62 rows and 49,152 bytes, including its database storage overhead. The volume of transaction data is about 31.3 million rows, and the application reads only the small aggregate and release metadata. The existing batch regional and bounded postcode queries took 353.481 and 103.663 seconds respectively. In this design they run during a deliberate refresh. The C drive reported 113,002,217,472 free bytes during the evaluation. This dashboard adds no persistent database objects.

Reproduce the page and interaction measurements by running the live dashboard test with `-s` as described in the [testing guide](dashboard_testing.md). Benchmark browser rendering and shared-server latency separately if deployed to a team environment.
