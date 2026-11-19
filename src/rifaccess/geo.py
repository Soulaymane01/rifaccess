"""Small geospatial helpers shared by the pipelines."""

from __future__ import annotations

from pathlib import Path

import geopandas as gpd
import pyproj

from .config import load_parameters


def metric_crs() -> str:
    """The metric CRS used for distance and area work."""
    return load_parameters()["project"]["crs_metric"]


def geographic_crs() -> str:
    """The storage CRS."""
    return load_parameters()["project"]["crs_geographic"]


def read_vector(path: str | Path, layer: str | None = None, **kwargs) -> gpd.GeoDataFrame:
    """Read a vector file and guarantee a CRS."""
    gdf = gpd.read_file(path, layer=layer, **kwargs)
    if gdf.crs is None:
        gdf = gdf.set_crs(geographic_crs())
    return gdf


def to_metric(gdf: gpd.GeoDataFrame, crs: str | None = None) -> gpd.GeoDataFrame:
    """Reproject to the metric CRS (EPSG:32630 by default)."""
    return gdf.to_crs(crs or metric_crs())


def check_crs(gdf: gpd.GeoDataFrame, crs: str | None = None) -> None:
    """Raise if the layer is not in the expected CRS."""
    expected = pyproj.CRS.from_user_input(crs or geographic_crs())
    if gdf.crs is None:
        raise ValueError("Layer has no CRS")
    if pyproj.CRS.from_user_input(gdf.crs) != expected:
        raise ValueError(f"Expected {expected}, got {gdf.crs}")
