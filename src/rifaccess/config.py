"""Project paths and configuration.

All thresholds and weights live in `config/parameters.yml`, not in code.
"""

from __future__ import annotations

import json
import os
from functools import lru_cache
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
CONFIG_DIR = ROOT / "config"
DATA_DIR = ROOT / "data"
RAW_DIR = DATA_DIR / "raw"
INTERIM_DIR = DATA_DIR / "interim"
PROCESSED_DIR = DATA_DIR / "processed"
OUTPUT_DIR = ROOT / "output"
MODELS_DIR = ROOT / "models"
MANIFEST = RAW_DIR / "MANIFEST.csv"
PARAMETERS = CONFIG_DIR / "parameters.yml"
SOURCES = CONFIG_DIR / "sources.json"


@lru_cache(maxsize=1)
def load_parameters() -> dict:
    """Load the project parameters (thresholds, weights, CRS, seasons)."""
    return yaml.safe_load(PARAMETERS.read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def load_sources() -> list[dict]:
    """Load the data source manifest."""
    return json.loads(SOURCES.read_text(encoding="utf-8"))["sources"]


def db_url(async_driver: bool = False) -> str:
    """PostgreSQL / PostGIS connection URL.
    
    Reads RIFACCESS_DB from environment, defaulting to local Docker container on port 5433.
    Use async_driver=True for async SQLAlchemy engines (psycopg_async).
    """
    default_url = "postgresql+psycopg://rifaccess:rifaccess@localhost:5433/rifaccess"
    url = os.getenv("RIFACCESS_DB", default_url)
    if async_driver and "postgresql+psycopg://" in url:
        return url.replace("postgresql+psycopg://", "postgresql+psycopg_async://")
    return url


def ensure_dirs() -> None:
    """Create the writable data and output directories."""
    for path in (
        INTERIM_DIR / "osm",
        PROCESSED_DIR,
        OUTPUT_DIR / "maps",
        OUTPUT_DIR / "tables",
        OUTPUT_DIR / "reports",
        MODELS_DIR,
    ):
        path.mkdir(parents=True, exist_ok=True)
