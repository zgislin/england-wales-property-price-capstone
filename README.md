# UK House Price Analysis

I undertook this project to analyse how UK house prices have changed over time. The data used in the project covers recorded property sales in England and Wales from 1995 to 2025.

I built a Python and PostgreSQL pipeline to prepare the data and a Streamlit dashboard to explore it. The dashboard compares sale prices and volumes across regions, property types and postcodes. It includes a regional heat map, an address-level sale history, future price estimates based on local trends and an illustrative mortgage income calculator.

## Run locally

Install the Python dependencies from `requirements.txt`, configure the [local PostgreSQL login](docs/security_review.md), and prepare the [analytical release](docs/dashboard_architecture.md#release-and-refresh). Then run this command from the repository root in your project environment.

```bash
python -m streamlit run dashboard.py --server.address 127.0.0.1
```

Open the [local dashboard](http://127.0.0.1:8501). The [dashboard guide](docs/dashboard_user_guide.md) explains the available views and how the estimates are calculated.
