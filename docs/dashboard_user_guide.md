# Dashboard user guide

Open the dashboard from the URL in your terminal and select an analysis page in the sidebar.

The sidebar groups navigation and filters separately. Each page shows its active period, reporting population, price basis and coverage above the headline figures. Regional **Select all** includes **Unknown geography**, which remains unranked. **Clear all** empties the comparison so you can choose specific regions. Expand the sections beneath the main charts for sales breakdowns, detailed results and CSV downloads.

| Page | What you can do |
| --- | --- |
| National overview | Compare annual nominal and inflation-adjusted medians, volume and year-on-year growth. Select any complete start and end years and switch reporting populations. The source count covers the entire approved release. Selected sales count covers your years and population. |
| Regions and countries | Switch between regional comparisons and England versus Wales. Choose multiple named groups, available years and a price basis. Rankings, counts and coverage appear alongside the price series. Choose Unknown geography to inspect unassigned sales. |
| Property types | Compare detached, semi-detached, terraced, flat/maisonette and other sales. Select multiple types, a price basis and available years. The comparison table gives changes in pounds and percentages with both sales counts. |
| Postcode exploration | Search a postcode identifier or choose an area, then district, then sector. Choose any comparison years from 1995 to 2025 and either reporting population. The chart shows observed annual medians and sales, and the download includes means and year-on-year growth. [Postcode detail](postcode_exploration.md) |
| Housing market map | Use the year slider beneath the map to see median prices or annual changes for England's regions and Wales. Compare the highest regional median, highest annual change and highest full-postcode median from at least 30 Category A sales. Later years project regional prices using each region's latest five-year growth rate. |
| Data quality and methodology | Inspect postcode and CPIH match rates, unresolved postcodes, Category B counts, source releases, inflation treatment and aggregate timestamps. |

Category A is the provisional default. Combined figures include Category A and B. National and postcode figures support both populations annually. The region and property-type exports support annual Category A and the combined population at 1995, 2021 and 2025. England versus Wales supports those three years for both populations. Endpoint-only comparisons show separate dots for the available years. The published postcode benchmark is available in an expander. The rankings require 30 sales at both endpoints and a known group. Nominal amounts are the prices paid. Real amounts express each sale in March 2026 pounds.

Hover over a plot point for its value and supporting sales count. Use **Download table (.csv)** to take the displayed analytical rows into a spreadsheet. Selected groups do not change the definition of the overall national median. This dashboard describes properties that sold, so changes in the mix of sales can change the median independently of like-for-like prices.

In **Postcode exploration**, switch **Postcode view** to **Find a home**. Enter a full postcode and choose a house number or name. Flats appear as separate options when the transaction record identifies a unit. The view shows the home's last recorded sale, its available sale history, and quarterly medians and counts for the full postcode through the end of 2025. The medians describe homes sold in each quarter. Listing duration and buyer demand are unavailable in the source data.

Under **Regional sales volume** on the **Housing market map**, choose **Full year** or **Q1–Q4** to see which region recorded the most sales for the year selected on the slider.

Below the home’s postcode chart, **Future price estimate** defaults to 2030. It fits a linear regression to the logarithm of local annual median prices and compounds the fitted growth rate from the home’s last recorded sale. The model uses the selected reporting population and tries the postcode sector, district and area in that order. It requires five annual medians with at least 30 sales each in the last ten complete years, including one of the two latest years. The home’s last sale must also fall within that ten-year window. A more tailored estimate would use recent comparable sales and property details such as floor area, bedrooms, condition, renovations and remaining lease length.

Under **Estimated income to buy this home**, adjust the deposit and mortgage multiple. The dashboard subtracts the deposit from the price and divides the remaining mortgage by the selected multiple to estimate gross annual household income. It shows the result at the last recorded sale price and, when available, at the selected year’s projected price.
