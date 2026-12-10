"""Official source URLs and local locations for data acquisition."""

from dataclasses import dataclass
from pathlib import Path

RAW_DIR = Path(__file__).resolve().parents[1] / "data" / "raw"
YEARLY_PAGE = "https://www.gov.uk/government/statistical-data-sets/price-paid-data-yearly-file"
ARCHIVE_PAGE = (
    "https://www.data.gov.uk/dataset/314f77b3-e702-4545-8bcb-9ef8262ea0fd/"
    "archived-price-paid-data-1995-to-2017"
)
PROPERTY_HOSTS = {
    "price-paid-data.publicdata.landregistry.gov.uk",
    "prod.publicdata.landregistry.gov.uk.s3-website-eu-west-1.amazonaws.com",
}


@dataclass(frozen=True)
class Source:
    """Describe one published file and its path relative to the raw directory."""

    url: str
    path: str
    dataset: str
    release: str


PROPERTY_2025 = Source(
    "https://price-paid-data.publicdata.landregistry.gov.uk/pp-2025.csv",
    "price_paid/pp-2025.csv", "price_paid", "2025",
)
CPIH = Source(
    "https://www.ons.gov.uk/generator?format=csv"
    "&uri=%2Feconomy%2Finflationandpriceindices%2Ftimeseries%2Fl522%2Fmm23",
    "cpih/l522.csv", "cpih", "L522",
)
POSTCODES = Source(
    "https://www.arcgis.com/sharing/rest/content/items/"
    "6fff67d204fd4f339591ed667a6e3642/data",
    "postcodes/onspd-may-2026.zip", "postcodes", "May 2026",
)
