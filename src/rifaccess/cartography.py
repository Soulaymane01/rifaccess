"""Professional cartography utilities for RifAccess static maps.

Implements a single reusable, parameterized mapping style across all project maps:
- Projection: EPSG:32630 (UTM 30N, metres), verified via `.crs`, equal aspect.
- Mandatory elements in French: message-driven title, subtitle (indicator, thresholds,
  scenario, units), legend with title/units/class counts, metric scale bar, North arrow,
  and footer (sources, production date, projection).
- Colorblind-safe palettes (ColorBrewer / viridis / Okabe-Ito), explicit 4-7 classes,
  shared scale for comparative panels.
- Visual hierarchy: white background -> grayscale hillshade (~0.4 alpha) -> subject
  choropleth/raster -> thin commune boundaries -> major roads (gray) -> thick province
  boundaries -> subject points (most critical drawn last) -> non-overlapping labels.
- Dual export: 300 dpi PNG + vector SVG, white background, bbox_inches="tight".
"""

from __future__ import annotations

import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

os.environ.pop("PROJ_LIB", None)
os.environ.pop("PROJ_DATA", None)

import geopandas as gpd
import matplotlib.patches as mpatches
import matplotlib.patheffects as pe
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import rasterio
from matplotlib.colors import BoundaryNorm, LightSource, ListedColormap
from rasterio.merge import merge as rasterio_merge
from rasterio.warp import Resampling, calculate_default_transform, reproject

from rifaccess.config import INTERIM_DIR, OUTPUT_DIR, RAW_DIR

# ---------------------------------------------------------------------------
# Global Cartographic Configuration (no hardcoded values inside functions)
# ---------------------------------------------------------------------------
TARGET_CRS = "EPSG:32630"
TARGET_CRS_LABEL = "EPSG:32630 (WGS 84 / UTM zone 30N)"
FONT_FAMILY = "DejaVu Sans"
TITLE_PT = 15
SUBTITLE_PT = 10.5
LEGEND_PT = 9.5
LABEL_PT = 8.5
FOOTER_PT = 8
EXPORT_DPI = 300
HILLSHADE_ALPHA = 0.40
MAX_RAW_POINTS = 1000
DEFAULT_FIGSIZE = (11.0, 9.0)

OSM_PBF_PATH = RAW_DIR / "osm" / "morocco-latest.osm.pbf"
DEM_RAW_DIR = RAW_DIR / "dem"
RASTERS_DIR = INTERIM_DIR / "rasters"
MAPS_DIR = OUTPUT_DIR / "maps"

# Colorblind-safe palettes (Okabe-Ito)
OKABE_ITO = [
    "#0072B2",  # blue
    "#E69F00",  # orange
    "#009E73",  # bluish green
    "#CC79A7",  # reddish purple
    "#56B4E9",  # sky blue
    "#D55E00",  # vermillion
    "#F0E442",  # yellow
    "#332288",  # indigo
]

_ROADS_CACHE: dict[tuple[float, float, float, float], gpd.GeoDataFrame] = {}


def configure_typography() -> None:
    """Enforce a single clean font family across all matplotlib elements."""
    plt.rcParams["font.family"] = "sans-serif"
    plt.rcParams["font.sans-serif"] = [FONT_FAMILY, "Arial", "Helvetica"]
    plt.rcParams["axes.unicode_minus"] = False


def ensure_crs(gdf: gpd.GeoDataFrame, target_crs: str = TARGET_CRS) -> gpd.GeoDataFrame:
    """Verify `.crs` and reproject to EPSG:32630 before any calculation or plotting."""
    if gdf is None or gdf.empty:
        return gdf
    if gdf.crs is None:
        raise ValueError("GeoDataFrame has no CRS defined; cannot safely reproject to EPSG:32630.")
    out = gdf if str(gdf.crs).upper() == target_crs.upper() else gdf.to_crs(target_crs)
    if out.crs is None or out.crs.to_epsg() != 32630:
        raise AssertionError(f"CRS verification failed: expected EPSG:32630, got {out.crs}")
    return out


def compute_hillshade(
    dem_arr: np.ndarray,
    transform: Any,
    azdeg: float = 315.0,
    altdeg: float = 45.0,
    vert_exag: float = 2.0,
) -> np.ndarray:
    """Compute a subtle grayscale hillshade array from a metric DEM."""
    dem_f = dem_arr.astype(np.float32, copy=True)
    mask = ~np.isfinite(dem_f)
    if np.all(mask):
        return np.full_like(dem_f, np.nan)
    fill_val = float(np.nanmedian(dem_f))
    dem_f[mask] = fill_val
    dx = abs(float(transform.a))
    dy = abs(float(transform.e))
    ls = LightSource(azdeg=azdeg, altdeg=altdeg)
    hs = ls.hillshade(dem_f, vert_exag=vert_exag, dx=dx, dy=dy)
    hs[mask] = np.nan
    return hs


def load_hillshade_for_bounds(
    bounds_m: tuple[float, float, float, float],
    dem_metric_path: Path | None = None,
) -> tuple[np.ndarray | None, list[float] | None]:
    """Load or build a grayscale hillshade in EPSG:32630 for the given metric bounds."""
    if dem_metric_path is not None and dem_metric_path.exists():
        with rasterio.open(dem_metric_path) as src:
            if src.crs is None or src.crs.to_epsg() != 32630:
                raise AssertionError(f"DEM raster CRS must be EPSG:32630, got {src.crs}")
            dem = src.read(1).astype(np.float32)
            if src.nodata is not None:
                dem = np.where(dem == src.nodata, np.nan, dem)
            hs = compute_hillshade(dem, src.transform)
            ext = [src.bounds.left, src.bounds.right, src.bounds.bottom, src.bounds.top]
            return hs, ext

    tiles = sorted(DEM_RAW_DIR.glob("Copernicus_DSM_COG_10_*_DEM.tif"))
    if not tiles:
        return None, None
    srcs = [rasterio.open(t) for t in tiles]
    try:
        mosaic, mosaic_tr = rasterio_merge(srcs, res=(0.002, 0.002))
        dem_4326 = mosaic[0].astype(np.float32)
        src_nodata = srcs[0].nodata
        if src_nodata is not None:
            dem_4326 = np.where(dem_4326 == src_nodata, np.nan, dem_4326)
        src_crs = srcs[0].crs
        dst_tr, dst_w, dst_h = calculate_default_transform(
            src_crs,
            TARGET_CRS,
            dem_4326.shape[1],
            dem_4326.shape[0],
            *rasterio.transform.array_bounds(dem_4326.shape[0], dem_4326.shape[1], mosaic_tr),
        )
        dem_32630 = np.full((dst_h, dst_w), np.nan, dtype=np.float32)
        reproject(
            source=dem_4326,
            destination=dem_32630,
            src_transform=mosaic_tr,
            src_crs=src_crs,
            src_nodata=np.nan,
            dst_transform=dst_tr,
            dst_crs=TARGET_CRS,
            dst_nodata=np.nan,
            resampling=Resampling.bilinear,
        )
        hs = compute_hillshade(dem_32630, dst_tr, vert_exag=2.5)
        b_left, b_bottom, b_right, b_top = rasterio.transform.array_bounds(dst_h, dst_w, dst_tr)
        return hs, [b_left, b_right, b_bottom, b_top]
    finally:
        for s in srcs:
            s.close()


def load_major_roads(
    study_gdf_m: gpd.GeoDataFrame,
    pbf_path: Path = OSM_PBF_PATH,
) -> gpd.GeoDataFrame:
    """Load major OSM roads (motorway, trunk, primary, secondary) in EPSG:32630."""
    if not pbf_path.exists():
        return gpd.GeoDataFrame(geometry=[], crs=TARGET_CRS)
    b4326 = tuple(round(float(x), 3) for x in study_gdf_m.to_crs("EPSG:4326").total_bounds)
    if b4326 in _ROADS_CACHE:
        return _ROADS_CACHE[b4326]
    try:
        roads = gpd.read_file(
            pbf_path,
            layer="lines",
            bbox=b4326,
            where="highway IN ('motorway', 'trunk', 'primary', 'secondary')",
        )
        roads_m = ensure_crs(roads, TARGET_CRS)
        roads_m = gpd.clip(roads_m, study_gdf_m.geometry.union_all())
        _ROADS_CACHE[b4326] = roads_m
        return roads_m
    except Exception:
        return gpd.GeoDataFrame(geometry=[], crs=TARGET_CRS)


def add_scale_bar(ax: plt.Axes, loc: str = "lower right") -> None:
    """Draw a metric scale bar (m / km) calculated directly from EPSG:32630 axis bounds."""
    x0, x1 = ax.get_xlim()
    y0, y1 = ax.get_ylim()
    width_m = x1 - x0
    height_m = y1 - y0
    if width_m <= 0 or height_m <= 0:
        return

    target_m = width_m * 0.20
    candidates_m = [500, 1000, 2000, 5000, 10000, 20000, 25000, 40000, 50000, 100000]
    bar_m = min(candidates_m, key=lambda c: abs(c - target_m))

    pad_x = width_m * 0.04
    pad_y = height_m * 0.045
    bar_h = height_m * 0.012

    bx0 = (x1 - pad_x - bar_m) if "right" in loc else (x0 + pad_x)
    by0 = y0 + pad_y

    bg = mpatches.Rectangle(
        (bx0 - width_m * 0.012, by0 - height_m * 0.015),
        bar_m + width_m * 0.024,
        bar_h + height_m * 0.045,
        facecolor="white",
        edgecolor="#D1D5DB",
        linewidth=0.6,
        alpha=0.88,
        zorder=11,
    )
    ax.add_patch(bg)

    half = bar_m / 2.0
    ax.add_patch(mpatches.Rectangle((bx0, by0), half, bar_h, facecolor="#111827", edgecolor="#111827", linewidth=0.6, zorder=12))
    ax.add_patch(mpatches.Rectangle((bx0 + half, by0), half, bar_h, facecolor="white", edgecolor="#111827", linewidth=0.6, zorder=12))

    label_end = f"{int(bar_m / 1000)} km" if bar_m >= 1000 else f"{int(bar_m)} m"
    label_mid = f"{bar_m / 2000:g}" if bar_m >= 1000 else f"{int(bar_m / 2)}"
    ty = by0 + bar_h + height_m * 0.008
    ax.text(bx0, ty, "0", fontsize=7.5, ha="center", va="bottom", color="#111827", zorder=12)
    ax.text(bx0 + half, ty, label_mid, fontsize=7.5, ha="center", va="bottom", color="#111827", zorder=12)
    ax.text(bx0 + bar_m, ty, label_end, fontsize=7.5, ha="center", va="bottom", color="#111827", weight="bold", zorder=12)


def add_north_arrow(ax: plt.Axes) -> None:
    """Draw a clean, flat North arrow in the upper-right corner."""
    ax.annotate(
        "N",
        xy=(0.955, 0.945),
        xytext=(0.955, 0.875),
        xycoords="axes fraction",
        textcoords="axes fraction",
        ha="center",
        va="center",
        fontsize=10,
        weight="bold",
        color="#111827",
        arrowprops=dict(arrowstyle="-|>", color="#111827", lw=1.4, mutation_scale=13),
        zorder=12,
        bbox=dict(boxstyle="round,pad=0.2", facecolor="white", edgecolor="#D1D5DB", alpha=0.88, lw=0.6),
    )


def place_labels_no_overlap(
    ax: plt.Axes,
    gdf_m: gpd.GeoDataFrame,
    name_col: str,
    fontsize: float = LABEL_PT,
    bold: bool = True,
    offsets_m: dict[str, tuple[float, float]] | None = None,
    min_dist_m: float = 6000.0,
) -> None:
    """Place labels with a crisp white halo, skipping overlaps."""
    placed: list[tuple[float, float]] = []
    offsets_m = offsets_m or {}
    for _, row in gdf_m.iterrows():
        geom = row.geometry
        if geom is None or geom.is_empty:
            continue
        label = str(row[name_col])
        pt = geom.representative_point()
        dx, dy = offsets_m.get(label, (0.0, 0.0))
        x, y = pt.x + dx, pt.y + dy
        if any(np.hypot(x - px, y - py) < min_dist_m for px, py in placed):
            continue
        placed.append((x, y))
        txt = ax.text(
            x,
            y,
            label,
            fontsize=fontsize,
            ha="center",
            va="center",
            color="#111827",
            weight="bold" if bold else "normal",
            zorder=10,
        )
        txt.set_path_effects([pe.withStroke(linewidth=2.4, foreground="white")])


def frame_axis(ax: plt.Axes, bounds_m: tuple[float, float, float, float], pad_frac: float = 0.04) -> None:
    """Frame tightly on the study area in EPSG:32630 with equal aspect ratio."""
    minx, miny, maxx, maxy = bounds_m
    dx = (maxx - minx) * pad_frac
    dy = (maxy - miny) * pad_frac
    ax.set_xlim(minx - dx, maxx + dx)
    ax.set_ylim(miny - dy, maxy + dy)
    ax.set_aspect("equal")
    ax.set_axis_off()


def draw_base_context(
    ax: plt.Axes,
    communes_m: gpd.GeoDataFrame,
    provinces_m: gpd.GeoDataFrame,
    roads_m: gpd.GeoDataFrame | None = None,
    hillshade: tuple[np.ndarray | None, list[float] | None] = (None, None),
    commune_fill: str = "#F9FAFB",
    draw_commune_fill: bool = True,
) -> None:
    """Draw the standardized background stack: hillshade -> communes -> major roads -> provinces."""
    hs_arr, hs_ext = hillshade
    if draw_commune_fill:
        communes_m.plot(ax=ax, color=commune_fill, edgecolor="none", zorder=0.5)
    if hs_arr is not None and hs_ext is not None:
        ax.imshow(
            hs_arr,
            extent=hs_ext,
            cmap="Greys_r",
            vmin=0.0,
            vmax=1.0,
            alpha=HILLSHADE_ALPHA,
            origin="upper",
            zorder=1.0,
        )
    communes_m.boundary.plot(ax=ax, color="#6B7280", linewidth=0.45, alpha=0.85, zorder=3.0)
    if roads_m is not None and not roads_m.empty:
        roads_m.plot(ax=ax, color="#4B5563", linewidth=0.55, alpha=0.65, zorder=4.0)
    provinces_m.boundary.plot(ax=ax, color="#111827", linewidth=1.35, zorder=5.0)


def save_map_dual(
    fig: plt.Figure,
    out_stem: Path,
    dpi: int = EXPORT_DPI,
) -> tuple[Path, Path]:
    """Export both 300 dpi PNG and vector SVG with white background and tight bounding box."""
    out_stem.parent.mkdir(parents=True, exist_ok=True)
    png_path = out_stem.with_suffix(".png")
    svg_path = out_stem.with_suffix(".svg")
    fig.savefig(png_path, dpi=dpi, facecolor="white", bbox_inches="tight", pad_inches=0.15)
    fig.savefig(svg_path, facecolor="white", bbox_inches="tight", pad_inches=0.15)
    plt.close(fig)
    return png_path, svg_path


def render_project_map(
    *,
    communes_gdf: gpd.GeoDataFrame,
    title: str,
    subtitle: str,
    sources_text: str,
    out_stem: Path,
    panel_draw_fns: list[Any],
    panel_titles: list[str] | None = None,
    dem_metric_path: Path | None = None,
    include_roads: bool = True,
    figsize: tuple[float, float] = DEFAULT_FIGSIZE,
) -> tuple[Path, Path]:
    """Single reusable, parameterized entry point for all RifAccess static maps."""
    configure_typography()
    communes_m = ensure_crs(communes_gdf, TARGET_CRS)
    provinces_m = ensure_crs(communes_m.dissolve(by="province").reset_index(), TARGET_CRS)
    bounds_m = tuple(float(x) for x in communes_m.total_bounds)

    hillshade = load_hillshade_for_bounds(bounds_m, dem_metric_path=dem_metric_path)
    roads_m = load_major_roads(communes_m) if include_roads else gpd.GeoDataFrame(geometry=[], crs=TARGET_CRS)

    n_panels = len(panel_draw_fns)
    fig, axes = plt.subplots(1, n_panels, figsize=figsize, facecolor="white")
    axes_list = [axes] if n_panels == 1 else list(axes)

    for idx, (ax, draw_fn) in enumerate(zip(axes_list, panel_draw_fns)):
        ax.set_facecolor("white")
        draw_fn(ax, communes_m, provinces_m, roads_m, hillshade)
        frame_axis(ax, bounds_m, pad_frac=0.04)
        add_scale_bar(ax, loc="lower right")
        if idx == n_panels - 1:
            add_north_arrow(ax)
        if panel_titles and idx < len(panel_titles):
            ax.set_title(panel_titles[idx], fontsize=11.5, weight="bold", color="#111827", pad=8)

    fig.suptitle(title, fontsize=TITLE_PT, weight="bold", color="#111827", y=0.985)
    fig.text(0.5, 0.945 if n_panels == 1 else 0.935, subtitle, fontsize=SUBTITLE_PT, ha="center", color="#374151")

    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    footer = f"Sources : {sources_text} | Date de production : {today} | Projection : {TARGET_CRS_LABEL}"
    fig.text(0.01, 0.01, footer, fontsize=FOOTER_PT, color="#4B5563", ha="left")

    plt.tight_layout(rect=[0.0, 0.03, 1.0, 0.92 if n_panels == 1 else 0.91])
    return save_map_dual(fig, out_stem, dpi=EXPORT_DPI)


def discrete_cmap_and_norm(
    cmap_name: str,
    boundaries: list[float],
) -> tuple[ListedColormap, BoundaryNorm]:
    """Create a discrete colorblind-safe colormap (4-7 classes) and BoundaryNorm."""
    n_classes = len(boundaries) - 1
    base = plt.get_cmap(cmap_name)
    colors = [base(i / max(n_classes - 1, 1)) for i in range(n_classes)]
    cmap = ListedColormap(colors)
    norm = BoundaryNorm(boundaries, ncolors=n_classes, clip=True)
    return cmap, norm


def format_class_label(low: float, high: float, unit: str = "") -> str:
    """Human-readable French class label with thousands separators."""
    def fmt(value: float) -> str:
        if not np.isfinite(value):
            return "∞"
        if abs(value - round(value)) < 1e-9:
            return f"{int(round(value)):,}".replace(",", " ")
        return f"{value:,.1f}".replace(",", " ")

    return f"{fmt(low)} – {fmt(high)} {unit}".strip()


def draw_classed_points(
    ax: plt.Axes,
    gdf_m: gpd.GeoDataFrame,
    column: str,
    boundaries: list[float],
    *,
    cmap_name: str,
    legend_title: str,
    unit: str = "",
    markersize: float = 14.0,
    edgecolor: str = "white",
    linewidth: float = 0.25,
    alpha: float = 0.9,
    loc: str = "lower left",
    fmt: str = "%.0f",
) -> None:
    """Draw a classed point layer with an explicit, counted legend."""
    values = pd.to_numeric(gdf_m[column], errors="coerce")
    cmap, norm = discrete_cmap_and_norm(cmap_name, boundaries)
    gdf_m.plot(
        ax=ax,
        column=column,
        cmap=cmap,
        norm=norm,
        markersize=markersize,
        edgecolor=edgecolor,
        linewidth=linewidth,
        alpha=alpha,
        zorder=7,
    )
    handles = []
    for i in range(len(boundaries) - 1):
        lo, hi = boundaries[i], boundaries[i + 1]
        n = int(((values >= lo) & (values < hi)).sum())
        label = f"{format_class_label(lo, hi, unit)} ({n})"
        handles.append(mpatches.Patch(facecolor=cmap(i), edgecolor="white", label=label))
    ax.legend(
        handles=handles,
        title=legend_title,
        loc=loc,
        frameon=True,
        framealpha=0.92,
        fontsize=8,
        title_fontsize=8.5,
    )


def draw_categorical_points(
    ax: plt.Axes,
    gdf_m: gpd.GeoDataFrame,
    column: str,
    colors: dict[str, str],
    *,
    legend_title: str,
    markersize: float = 14.0,
    edgecolor: str = "white",
    linewidth: float = 0.25,
    loc: str = "lower left",
    order: list[str] | None = None,
) -> None:
    """Draw a categorical point layer with explicit counts in the legend."""
    values = gdf_m[column].astype(str)
    handles = []
    categories = order or list(colors)
    for category in categories:
        sub = gdf_m[values == category]
        if sub.empty:
            continue
        sub.plot(
            ax=ax,
            color=colors[category],
            markersize=markersize if category != "Neither" else max(4.0, markersize * 0.45),
            edgecolor=edgecolor if category != "Neither" else "none",
            linewidth=linewidth,
            zorder=7 if category != "Neither" else 6,
        )
        handles.append(
            mpatches.Patch(
                facecolor=colors[category],
                edgecolor="white",
                label=f"{category} ({len(sub)})",
            )
        )
    if handles:
        ax.legend(
            handles=handles,
            title=legend_title,
            loc=loc,
            frameon=True,
            framealpha=0.92,
            fontsize=8,
            title_fontsize=8.5,
        )
