# UK House Price Analysis

I undertook this project to analyse how UK house prices have changed over time. The data used in the project covers recorded property sales in England and Wales from 1995 to 2025.

I built a Python and PostgreSQL pipeline to prepare the data and a Streamlit dashboard to explore it. The dashboard compares sale prices and volumes across regions, property types and postcodes. It includes a regional heat map, an address-level sale history, future price estimates based on local trends and an illustrative mortgage income calculator.

## Run locally

A clean clone contains the application code and configuration templates. The PostgreSQL database, passwords and validated analytical evidence are Git-ignored and must be set up separately. Follow the [team setup guide](docs/team_setup.md) to obtain the matching database and evidence package, configure the administrator `.env` and the separate dashboard reader `.env.dashboard`, and register the release.

After installing `requirements.txt`, check the setup before starting the dashboard. From the repository root on macOS or Linux:

```sh
.venv/bin/python -m src.dashboard_data --check
.venv/bin/python -m streamlit run dashboard.py --server.address 127.0.0.1
```

On Windows, use your project environment's `python -m src.dashboard_data --check` and `python -m streamlit run dashboard.py --server.address 127.0.0.1`. Resolve any reported missing files or database configuration before launching.

For this Mac's PostgreSQL setup, data transfer and launcher scripts, follow [the Mac setup guide](docs/mac_setup.md).

Open the [local dashboard](http://127.0.0.1:8501). The [dashboard guide](docs/dashboard_user_guide.md) explains the available views and how the estimates are calculated.
