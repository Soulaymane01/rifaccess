#!/usr/bin/env python3
"""Mosaic the 8 provincial Stage 05 access rasters into TTH-wide map layers.

Inputs:
  data/interim/rasters/<slug>_access_health_summer.tif
  data/interim/rasters/<slug>_access_health_winter_moderate.tif

Outputs:
  dashboard/data/access_health_summer.png
  dashboard/data/access_health_winter.png
  dashboard/data/access_health.json   (MapLibre image-source corners + palette)

The rasters are EPSG:32630, 90 m and store minutes (with -9999 nodata). The
palette is the dashboard's existing 0/15/30/60/120/240 min ramp.
"""
from __future__ import annotations

import json
from pathlib import Path

import geopandas as gpd
import numpy as np
import rasterio
from PIL import Image
from pyproj import Transformer
from rasterio.merge import merge
from rasterio.features import rasterize
from rasterio.transform import array_bounds, from_bounds
from rasterio.warp import Resampling, reproject

ROOT = Path(__file__).resolve().parents[1]
RASTERS = ROOT / "data" / "interim" / "rasters"
OUT = ROOT / "dashboard" / "data"
PROVINCES = ["chefchaouen", "tanger-assilah", "mdiq-fnideq", "fahs-anjra", "al_hoceima", "larache", "tétouan", "ouezzane"]
STOPS = [0, 15, 30, 60, 120, 240]
COLORS = ["rgb(46,160,120)", "rgb(126,190,90)", "rgb(240,190,60)", "rgb(232,110,50)", "rgb(200,30,50)", "rgb(110,10,40)"]


def rgb(text: str) -> tuple[int, int, int]:
    return tuple(int(x) for x in text[text.index("(") + 1:text.index(")")].split(","))  # type: ignore[return-value]


RGB = np.array([rgb(c) for c in COLORS], dtype=np.float32)


def colorize(values: np.ma.MaskedArray) -> Image.Image:
    data = np.ma.filled(values.astype(np.float32), np.nan)
    valid = np.isfinite(data) & (data >= 0)
    clipped = np.nan_to_num(np.clip(data, STOPS[0], STOPS[-1]), nan=STOPS[0])
    out = np.zeros((*clipped.shape, 4), dtype=np.uint8)
    for ch in range(3):
        out[..., ch] = np.interp(clipped, STOPS, RGB[:, ch]).astype(np.uint8)
    out[..., 3] = np.where(valid, 255, 0).astype(np.uint8)
    return Image.fromarray(out, mode="RGBA")


def mosaic(season: str) -> tuple[np.ma.MaskedArray, tuple[float, float, float, float]]:
    paths = [RASTERS / f"{p}_access_health_{season}.tif" for p in PROVINCES]
    paths = [p for p in paths if p.exists()]
    if not paths:
        raise SystemExit(f"No {season} access rasters found")
    srcs = [rasterio.open(p) for p in paths]
    try:
        bounds = (
            min(s.bounds.left for s in srcs),
            min(s.bounds.bottom for s in srcs),
            max(s.bounds.right for s in srcs),
            max(s.bounds.top for s in srcs),
        )
        arr, transform = merge(srcs, bounds=bounds, res=90.0, nodata=-9999.0, dtype="float32")
        left, bottom, right, top = array_bounds(arr.shape[1], arr.shape[2], transform)
        to_ll = Transformer.from_crs(srcs[0].crs, "EPSG:4326", always_xy=True)
        corners = [to_ll.transform(left, top), to_ll.transform(right, top), to_ll.transform(right, bottom), to_ll.transform(left, bottom)]
        min_lon = min(c[0] for c in corners); max_lon = max(c[0] for c in corners)
        min_lat = min(c[1] for c in corners); max_lat = max(c[1] for c in corners)
        width, height = 1800, 1295
        dst_transform = from_bounds(min_lon, min_lat, max_lon, max_lat, width, height)
        dst = np.full((height, width), -9999.0, dtype="float32")
        reproject(
            source=arr[0], destination=dst,
            src_transform=transform, src_crs=srcs[0].crs, src_nodata=-9999.0,
            dst_transform=dst_transform, dst_crs="EPSG:4326", dst_nodata=-9999.0,
            resampling=Resampling.bilinear,
        )
        communes = gpd.read_file(ROOT / "data" / "interim" / "osm" / "tth_communes.gpkg").to_crs("EPSG:4326")
        shapes = [(geom, 1) for geom in communes.geometry if geom is not None and not geom.is_empty]
        territory = rasterize(shapes, out_shape=(height, width), transform=dst_transform, fill=0, dtype="uint8")
        dst = np.where(territory == 1, dst, -9999.0)
        masked = np.ma.masked_where((dst == -9999.0) | ~np.isfinite(dst), dst)
        return masked, (min_lon, min_lat, max_lon, max_lat)
    finally:
        for s in srcs:
            s.close()


def main() -> None:
    to_ll = Transformer.from_crs("EPSG:32630", "EPSG:4326", always_xy=True)
    for season, out_name in [("summer", "access_health_summer.png"), ("winter_moderate", "access_health_winter.png")]:
        data, _ = mosaic(season)
        img = colorize(data)
        path = OUT / out_name
        img.save(path, optimize=True)
        print(f"wrote {path.relative_to(ROOT)} {img.size[0]}x{img.size[1]} ({path.stat().st_size / 1e6:.2f} MB)")

    _, (min_lon, min_lat, max_lon, max_lat) = mosaic("summer")
    coordinates = [
        [round(min_lon, 6), round(max_lat, 6)],
        [round(max_lon, 6), round(max_lat, 6)],
        [round(max_lon, 6), round(min_lat, 6)],
        [round(min_lon, 6), round(min_lat, 6)],
    ]
    doc = {
        "source": "data/interim/rasters/<province>_access_health_{summer,winter_moderate}.tif — 8 TTH provinces, EPSG:32630, 90 m",
        "coordinates": coordinates,
        "stops_min": STOPS,
        "colors": COLORS,
        "provinces": PROVINCES,
    }
    (OUT / "access_health.json").write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"wrote {OUT / 'access_health.json'}")
    print("corners", coordinates)


if __name__ == "__main__":
    main()
