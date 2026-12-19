"""Inside Airbnb sources: the cities we know, where their files live, and the licence text.

A leaf module (pydantic and pathlib only), so `concierge.schemas`, the CLI and the ingestion
service can all import it without loading the database layer.
"""

from pathlib import Path

from pydantic import BaseModel, ConfigDict

_REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DATA_DIR = _REPO_ROOT / "data" / "raw"
DEFAULT_REJECTED_DIR = _REPO_ROOT / "data" / "rejected"

LICENSE = "CC BY 4.0"


class CitySource(BaseModel):
    model_config = ConfigDict(frozen=True)

    display_name: str
    base_url: str  # {snapshot} is replaced with the YYYY-MM-DD folder name


CITIES: dict[str, CitySource] = {
    "seattle": CitySource(
        display_name="Seattle",
        base_url="https://data.insideairbnb.com/united-states/wa/seattle/{snapshot}/",
    ),
}
