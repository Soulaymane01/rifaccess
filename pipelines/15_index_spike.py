#!/usr/bin/env python3
"""Stage 15 — isolation index spike for a province.

Builds and compares:

- the current R1 isolation score (time-deficit + vulnerability);
- the proposed Effective Access & Resilience Index (EARI), adding seasonality
  and capacity to access and need;
- companion metrics: 0–5 service bundle and Access Burden (person-hours/year);
- equity-group alternatives and their effect on R2 at 8M / 60 min.

Outputs
-------
output/tables/index_spike_douars.csv
output/tables/index_spike_summary.json
output/tables/index_spike_top_movers.csv
output/tables/index_equity_groups.csv
output/tables/index_r2_equity_comparison.csv
output/maps/index_old.png
output/maps/index_eari.png
output/maps/index_difference.png
output/maps/index_service_bundle.png
output/maps/index_equity_groups.png
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import geopandas as gpd
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.colors import BoundaryNorm, ListedColormap
from matplotlib.lines import Line2D

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from rifaccess.cartography import (
    draw_base_context,
    draw_categorical_points,
    draw_classed_points,
    ensure_crs,
    render_project_map,
)  # noqa: E402
from rifaccess.codes import normalize_douar_code  # noqa: E402
from rifaccess.config import INTERIM_DIR, OUTPUT_DIR, load_parameters  # noqa: E402
from rifaccess.demographics import allocate_primary_age, load_primary_age_by_commune  # noqa: E402
from rifaccess.index import (  # noqa: E402
    EARI_WEIGHTS,
    SERVICE_COLS,
    TRIP_FREQUENCY,
    add_access_burden,
    add_eari,
    attach_official_school_access,
)
from rifaccess.optimize import solve_mclp  # noqa: E402
from rifaccess.scaling import province_slug, scoped_name  # noqa: E402

NAVY = "#0B1F33"
TEAL = "#0F766E"
ORANGE = "#EA580C"
AMBER = "#F59E0B"
SLATE = "#64748B"
GREEN = "#059669"
RED = "#DC2626"


def json_safe(value):
    """Make numpy/pandas scalars JSON-compatible and turn NaN into null."""
    if isinstance(value, dict):
        return {str(k): json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_safe(v) for v in value]
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating,)):
        value = float(value)
    if isinstance(value, float) and not np.isfinite(value):
        return None
    return value


def build_metrics(df: pd.DataFrame, params: dict) -> pd.DataFrame:
    """Add the shared EARI/ABI metrics and the comparison ranks."""
    out = add_eari(df, params)
    primary = out["primary_age_population"] if "primary_age_population" in out else None
    out = add_access_burden(out, params, primary_children=primary)
    out["service_bundle_gap"] = 1.0 - out["service_bundle"] / 5.0

    beta = float(params["isolation"]["beta_vulnerability"])
    out["old_score_raw"] = out["isolation_score_winter_moderate"]
    out["old_recomputed"] = (
        100.0 * out["access_deficit"] * (1.0 + beta * out["need"]) / (1.0 + beta)
    )
    # Stage 05 leaves the old index blank when the HCP vulnerability index is
    # suppressed (114 located douars). Reconstruct it from the same documented
    # formula and flag those rows; this is not a location or target fallback.
    out["old_score_reconstructed"] = out["old_score_raw"].isna() & out["access_deficit"].notna()
    out["old_score"] = out["old_score_raw"].fillna(out["old_recomputed"])
    out["old_flag"] = (out["old_score"] >= 60.0).astype(int)

    # Ranks: 1 = most isolated; percentile 0–100, higher = more isolated.
    out["rank_old"] = out["old_score"].rank(ascending=False, method="min").astype("Int64")
    out["rank_eari"] = out["eari"].rank(ascending=False, method="min").astype("Int64")
    out["rank_change"] = out["rank_old"] - out["rank_eari"]
    out["pct_old"] = out["old_score"].rank(pct=True) * 100.0
    out["pct_eari"] = out["eari"].rank(pct=True) * 100.0
    out["pct_change"] = out["pct_eari"] - out["pct_old"]
    out["old_top20"] = out["old_score"] >= out["old_score"].quantile(0.8)
    return out


def group_row(df: pd.DataFrame, mask: pd.Series, name: str) -> dict:
    sub = df[mask]
    pop = sub["population"].fillna(0.0)
    covered = sub["time_health_centre_winter_moderate_min"] <= 60
    return {
        "group": name,
        "n": int(len(sub)),
        "population": int(pop.sum()),
        "baseline_60min_pct": round(float(100.0 * pop[covered].sum() / pop.sum()), 1) if pop.sum() else None,
        "mean_old": round(float(sub["old_score"].mean()), 1),
        "mean_eari": round(float(sub["eari"].mean()), 1),
        "mean_vulnerability": round(float(sub["need"].mean()), 2),
        "population_beyond_60min": int(pop[~covered].sum()),
    }


def r2_equity_comparison(df: pd.DataFrame, params: dict, province: str, slug: str) -> pd.DataFrame:
    """Run the 8M/60min portfolio under three equity-group definitions."""
    sites = pd.read_parquet(INTERIM_DIR / f"candidate_sites_{slug}_scored.parquet")
    sites = sites[sites["near_existing_health"] == 0].reset_index(drop=True)
    if "eligible_for_r2" in sites.columns:
        sites = sites[sites["eligible_for_r2"] == 1].reset_index(drop=True)
    matrix = pd.read_parquet(INTERIM_DIR / f"{slug}_site_douar_times.parquet")
    matrix["douar_code"] = normalize_douar_code(matrix["douar_code"])
    matrix["site_id"] = matrix["site_id"].astype(str)
    matrix = matrix[
        matrix["site_id"].isin(sites["site_id"])
        & matrix["douar_code"].isin(df["douar_code"])
    ].copy()
    matrix["j"] = matrix["site_id"].map({s: i for i, s in enumerate(sites["site_id"])})
    matrix = matrix.dropna(subset=["j"])
    matrix["j"] = matrix["j"].astype(int)

    pop = df["population"].fillna(0.0).to_numpy(dtype=float)
    if df["need"].notna().any():
        vuln = df["need"].to_numpy(dtype=float)
    else:
        print(f"WARNING: need unavailable for {province}; vulnerability weighting disabled")
        vuln = np.zeros(len(df), dtype=float)
    weights = pop * (1.0 + float(params["isolation"]["beta_vulnerability"]) * vuln)
    existing = df["time_health_centre_winter_moderate_min"].to_numpy(dtype=float)
    threshold = 60.0
    budget = 8_000_000.0
    cost = float(params["costs_mad"]["health_centre"])

    sub = matrix[matrix["time_winter_min"] <= threshold]
    coverage_map = sub.groupby("douar_code")["j"].apply(list).to_dict()
    coverage_sets = [coverage_map.get(d, []) for d in df["douar_code"]]
    uncovered = existing > threshold
    weights_thr = weights * uncovered
    site_groups = sites["commune_code"].astype(str).tolist()

    groups = {
        "vulnerability Q5 (current)": df["vuln_q5"],
        "EARI top 20%": df["eari_top20"],
        "vulnerability ∩ EARI": df["equity_intersection"],
    }

    rows = []
    for group_name, mask in groups.items():
        equity_idx = np.where(mask.to_numpy())[0].tolist()
        eq_total = sum(weights_thr[i] for i in equity_idx)
        probe = solve_mclp(
            weights_thr.tolist(), coverage_sets, [cost] * len(sites), budget,
            equity_indices=equity_idx, equity_first=True,
            site_groups=site_groups, max_per_group=1, time_limit_s=10.0, deterministic=True,
        )
        floor = 0.5 * probe.equity_weight / eq_total if eq_total > 0 else 0.0

        for plan_name, kwargs in (
            ("efficient", {}),
            ("balanced", {"equity_min_fraction": floor}),
            ("equity_first", {"equity_first": True}),
        ):
            res = solve_mclp(
                weights_thr.tolist(), coverage_sets, [cost] * len(sites), budget,
                equity_indices=equity_idx, site_groups=site_groups,
                max_per_group=1, time_limit_s=10.0, deterministic=True, **kwargs,
            )
            selected = sites.iloc[res.selected]
            site_time = (
                matrix[matrix["j"].isin(res.selected)]
                .groupby("douar_code")["time_winter_min"].min()
                .reindex(df["douar_code"]).to_numpy(dtype=float)
            )
            after = np.where(np.isfinite(site_time), np.minimum(existing, site_time), existing)
            before_cov = existing <= threshold
            after_cov = after <= threshold
            mask_arr = mask.to_numpy()
            rows.append({
                "equity_group": group_name,
                "plan": plan_name,
                "coverage_gain_pp": round(float(100.0 * pop[after_cov & ~before_cov].sum() / pop.sum()), 2),
                "people_reached": int(pop[after_cov & ~before_cov].sum()),
                "group_population": int(pop[mask_arr].sum()),
                "group_baseline_60min_pct": round(float(100.0 * pop[mask_arr & before_cov].sum() / pop[mask_arr].sum()), 1) if pop[mask_arr].sum() else None,
                "group_newly_covered": int(pop[mask_arr & after_cov & ~before_cov].sum()),
                "sites_selected": len(res.selected),
                "selected_communes": ";".join(sorted(selected["commune_name_fr"].dropna().unique().tolist())),
            })
    return pd.DataFrame(rows)


def _point_map(
    df: pd.DataFrame,
    column: str,
    title: str,
    subtitle: str,
    out_path: Path,
    *,
    province: str,
    slug: str,
    boundaries: list[float],
    cmap_name: str,
    legend_title: str,
    unit: str = "",
    markersize: float = 14,
) -> None:
    communes = gpd.read_file(INTERIM_DIR / "osm" / "tth_communes.gpkg")
    prov = communes[communes["province"].astype(str) == province]
    points = ensure_crs(
        gpd.GeoDataFrame(df, geometry=gpd.points_from_xy(df["lon"], df["lat"]), crs="EPSG:4326")
    )

    def draw(ax, communes_m, provinces_m, roads_m, hillshade):
        draw_base_context(ax, communes_m, provinces_m, roads_m, hillshade)
        draw_classed_points(
            ax, points, column, boundaries,
            cmap_name=cmap_name,
            legend_title=legend_title,
            unit=unit,
            markersize=markersize,
        )

    render_project_map(
        communes_gdf=prov,
        title=title,
        subtitle=subtitle,
        sources_text="HCP RGPH 2024, OpenStreetMap, Copernicus DEM GLO-30 ; RifAccess Stage 15",
        out_stem=out_path.with_suffix(""),
        panel_draw_fns=[draw],
        dem_metric_path=INTERIM_DIR / "rasters" / f"{slug}_dem_30m.tif",
        figsize=(11, 9),
    )


def plot_points(df: pd.DataFrame, column: str, title: str, out_path: Path, *, province: str, slug: str, cmap: str = "YlOrBr", vmin=None, vmax=None, label=None):
    if column == "pct_change":
        boundaries = [-50, -30, -15, 0, 15, 30, 50]
        cmap_name = "RdBu"
        legend_title = "Variation de rang (points de percentile)"
        subtitle = "Positif = l'EARI classe le douar comme plus isolé ; échelle divergente commune"
    else:
        boundaries = [0, 20, 40, 60, 80, 100]
        cmap_name = "YlOrBr"
        legend_title = label or column
        subtitle = f"Douars localisés uniquement ; {len(df)} douars dans {province}"
    _point_map(
        df, column, title, subtitle, out_path,
        province=province, slug=slug,
        boundaries=boundaries, cmap_name=cmap_name,
        legend_title=legend_title, unit="/100" if column != "pct_change" else "pts",
    )


def plot_service_bundle(df: pd.DataFrame, out_path: Path, province: str, slug: str):
    communes = gpd.read_file(INTERIM_DIR / "osm" / "tth_communes.gpkg")
    prov = communes[communes["province"].astype(str) == province]
    points = ensure_crs(
        gpd.GeoDataFrame(df, geometry=gpd.points_from_xy(df["lon"], df["lat"]), crs="EPSG:4326")
    )
    points["bundle_label"] = points["service_bundle"].astype("Int64").astype(str)
    colors = {
        "0": "#D55E00", "1": "#E69F00", "2": "#F0E442",
        "3": "#56B4E9", "4": "#009E73", "5": "#0072B2",
    }

    def draw(ax, communes_m, provinces_m, roads_m, hillshade):
        draw_base_context(ax, communes_m, provinces_m, roads_m, hillshade)
        draw_categorical_points(
            ax, points, "bundle_label", colors,
            legend_title="Services dans le seuil (sur 5)",
            markersize=15,
            order=[str(i) for i in range(6)],
        )

    render_project_map(
        communes_gdf=prov,
        title=f"Panier de services essentiels — {province}",
        subtitle=f"Route 30 · école 30 · collège 60 · santé 60 · hôpital 120 min (hiver) ; {len(df)} douars localisés",
        sources_text="HCP RGPH 2024, OpenStreetMap, Copernicus DEM GLO-30 ; RifAccess Stage 15",
        out_stem=out_path.with_suffix(""),
        panel_draw_fns=[draw],
        dem_metric_path=INTERIM_DIR / "rasters" / f"{slug}_dem_30m.tif",
        figsize=(11, 9),
    )


def plot_equity_groups(df: pd.DataFrame, out_path: Path, province: str, slug: str):
    communes = gpd.read_file(INTERIM_DIR / "osm" / "tth_communes.gpkg")
    prov = communes[communes["province"].astype(str) == province]
    points = ensure_crs(
        gpd.GeoDataFrame(df, geometry=gpd.points_from_xy(df["lon"], df["lat"]), crs="EPSG:4326")
    )
    category = np.select(
        [df["vuln_q5"] & df["eari_top20"], df["eari_top20"], df["vuln_q5"]],
        ["Les deux", "EARI seul", "Vulnérabilité seule"],
        default="Aucun",
    )
    points["equity_group"] = category
    colors = {
        "Les deux": "#CC79A7",
        "EARI seul": "#0072B2",
        "Vulnérabilité seule": "#D55E00",
        "Aucun": "#CBD5E1",
    }

    def draw(ax, communes_m, provinces_m, roads_m, hillshade):
        draw_base_context(ax, communes_m, provinces_m, roads_m, hillshade)
        draw_categorical_points(
            ax, points, "equity_group", colors,
            legend_title="Groupe d'équité",
            markersize=15,
            order=list(colors),
        )

    render_project_map(
        communes_gdf=prov,
        title="Groupes d'équité — vulnérabilité vs EARI",
        subtitle="Intersection = forte vulnérabilité ET fort EARI ; recommandée pour la contrainte d'équité R2",
        sources_text="HCP RGPH 2024, OpenStreetMap, Copernicus DEM GLO-30 ; RifAccess Stage 15",
        out_stem=out_path.with_suffix(""),
        panel_draw_fns=[draw],
        dem_metric_path=INTERIM_DIR / "rasters" / f"{slug}_dem_30m.tif",
        figsize=(11, 9),
    )


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--province", default="Chefchaouen")
    args = ap.parse_args()
    province = args.province
    slug = province_slug(province)

    params = load_parameters()
    tables = OUTPUT_DIR / "tables"
    maps = OUTPUT_DIR / "maps"
    tables.mkdir(parents=True, exist_ok=True)
    maps.mkdir(parents=True, exist_ok=True)

    demand = pd.read_parquet(INTERIM_DIR / f"douars_access_{slug}.parquet")
    demand["douar_code"] = normalize_douar_code(demand["douar_code"])
    demand["commune_code"] = demand["commune_code"].astype(str)
    official_access = INTERIM_DIR / f"douars_access_{slug}_official_schools.parquet"
    if official_access.exists():
        access = pd.read_parquet(official_access)
        access["douar_code"] = normalize_douar_code(access["douar_code"])
        demand = attach_official_school_access(demand, access)
    else:
        print("WARNING: official school access missing; EARI/ABI use old Stage 05 school times")

    primary = load_primary_age_by_commune(set(demand["commune_code"]))
    demand_all = allocate_primary_age(demand, primary)
    demand_all = demand_all.sort_values("douar_code").reset_index(drop=True)
    demand = demand_all[demand_all["time_health_centre_winter_moderate_min"].notna()].reset_index(drop=True)
    print(
        f"located demand: {len(demand)} of {len(demand_all)} douars "
        f"({len(demand_all) - len(demand)} unlocated excluded from the index)"
    )

    df = build_metrics(demand, params)
    has_index = bool(df["old_score"].notna().any() and df["eari"].notna().any())

    # Core comparison. Al Hoceima has no vulnerability, so both indices stay
    # NaN; do not manufacture top-20 overlap from NaN ranks.
    old_max_diff = float((df["old_score"] - df["old_recomputed"]).abs().max()) if has_index else None
    spearman = float(df["old_score"].corr(df["eari"], method="spearman")) if has_index else None
    pearson = float(df["old_score"].corr(df["eari"])) if has_index else None
    k20 = min(20, len(df))
    k50 = min(50, len(df))
    top20_overlap = (
        len(set(df.nlargest(k20, "old_score")["douar_code"]) & set(df.nlargest(k20, "eari")["douar_code"]))
        if has_index and k20 > 0 else None
    )
    top50_overlap = (
        len(set(df.nlargest(k50, "old_score")["douar_code"]) & set(df.nlargest(k50, "eari")["douar_code"]))
        if has_index and k50 > 0 else None
    )
    top20pct_overlap = (
        len(set(df[df["old_top20"]]["douar_code"]) & set(df[df["eari_top20"]]["douar_code"]))
        if has_index else None
    )

    equity_rows = [
        group_row(df, df["vuln_q5"], "Vulnerability Q5 (current)"),
        group_row(df, df["eari_top20"], "EARI top 20%"),
        group_row(df, df["equity_intersection"], "Vulnerability ∩ EARI"),
    ]
    equity_df = pd.DataFrame(equity_rows)
    equity_df.to_csv(tables / f"{scoped_name('index_equity_groups', slug)}.csv", index=False, encoding="utf-8-sig")

    rpm = r2_equity_comparison(df, params, province, slug)
    rpm.to_csv(tables / f"{scoped_name('index_r2_equity_comparison', slug)}.csv", index=False, encoding="utf-8-sig")

    df["top20_status"] = np.select(
        [
            df["old_top20"] & df["eari_top20"],
            df["eari_top20"] & ~df["old_top20"],
            df["old_top20"] & ~df["eari_top20"],
        ],
        ["Stayed", "Entered", "Left"],
        default="Outside",
    )
    change_cols = [
        "douar_code", "commune_fr", "direction", "population", "confidence",
        "old_score", "eari", "rank_old", "rank_eari", "rank_change",
        "service_bundle", "seasonal_gap_min", "need", "abi_total",
    ]
    if has_index:
        top20_changes = df[df["top20_status"].isin(["Entered", "Left"])].copy()
        top20_changes["direction"] = np.where(
            top20_changes["top20_status"] == "Entered",
            "Entered the EARI top 20%",
            "Left the EARI top 20%",
        )
        top20_changes = top20_changes.sort_values("rank_change", ascending=False)
        top20_changes[change_cols].to_csv(
            tables / f"{scoped_name('index_top20_changes', slug)}.csv",
            index=False, encoding="utf-8-sig",
        )
        movers = pd.concat([
            df[(df["old_score"] >= 20) | (df["eari"] >= 20)]
            .nlargest(8, "rank_change")
            .assign(direction="New index ranks more isolated"),
            df[(df["old_score"] >= 20) | (df["eari"] >= 20)]
            .nsmallest(8, "rank_change")
            .assign(direction="New index ranks less isolated"),
        ], ignore_index=True)
    else:
        top20_changes = pd.DataFrame(columns=change_cols)
        movers = pd.DataFrame(columns=change_cols)
        top20_changes.to_csv(
            tables / f"{scoped_name('index_top20_changes', slug)}.csv",
            index=False, encoding="utf-8-sig",
        )
    movers[change_cols].to_csv(tables / f"{scoped_name('index_spike_top_movers', slug)}.csv", index=False, encoding="utf-8-sig")

    df.to_csv(tables / f"{scoped_name('index_spike_douars', slug)}.csv", index=False, encoding="utf-8-sig")

    summary = {
        "pilot": province,
        "n_douars_total": int(len(demand_all)),
        "n_douars_located": int(len(df)),
        "douars_unlocated": int(len(demand_all) - len(df)),
        "population_total": int(demand_all["population"].sum()),
        "population_located": int(df["population"].sum()),
        "population_unlocated": int(demand_all.loc[demand_all["confidence"] == "unlocated", "population"].sum()),
        "n_douars": int(len(df)),
        "population": int(df["population"].sum()),
        "weights": EARI_WEIGHTS,
        "trip_frequency": TRIP_FREQUENCY,
        "old_recomputed_max_abs_diff": round(old_max_diff, 4) if old_max_diff is not None else None,
        "old_score_available_n": int(df["old_score_raw"].notna().sum()),
        "old_score_reconstructed_n": int(df["old_score_reconstructed"].sum()),
        "old": {
            "mean": round(float(df["old_score"].mean()), 2),
            "median": round(float(df["old_score"].median()), 2),
            "p90": round(float(df["old_score"].quantile(0.9)), 2),
            "flag_60_n": int((df["old_score"] >= 60).sum()),
            "flag_60_population": int(df.loc[df["old_score"] >= 60, "population"].sum()),
        },
        "eari": {
            "mean": round(float(df["eari"].mean()), 2),
            "median": round(float(df["eari"].median()), 2),
            "p90": round(float(df["eari"].quantile(0.9)), 2),
            "top20_threshold": round(float(df["eari"].quantile(0.8)), 2),
            "flag_60_n": int((df["eari"] >= 60).sum()),
            "flag_60_population": int(df.loc[df["eari"] >= 60, "population"].sum()),
        },
        "comparison": {
            "spearman": round(spearman, 3) if spearman is not None else None,
            "pearson": round(pearson, 3) if pearson is not None else None,
            "top20_overlap": int(top20_overlap) if top20_overlap is not None else None,
            "top20_k": int(k20),
            "top50_overlap": int(top50_overlap) if top50_overlap is not None else None,
            "top50_k": int(k50),
            "top20pct_overlap": int(top20pct_overlap) if top20pct_overlap is not None else None,
        },
        "service_bundle": {
            str(int(k)): {
                "douars": int(v),
                "population": int(df.loc[df["service_bundle"] == k, "population"].sum()),
            }
            for k, v in df["service_bundle"].value_counts().sort_index().items()
        },
        "seasonal": {
            "median_gap_min": round(float(df["seasonal_gap_min"].median()), 1),
            "p90_gap_min": round(float(df["seasonal_gap_min"].quantile(0.9)), 1),
            "max_gap_min": round(float(df["seasonal_gap_min"].max()), 1),
            "share_gt_30min_pct": round(float(100.0 * (df["seasonal_gap_min"] > 30).mean()), 1),
        },
        "capacity": {
            "e2sfca_median": round(float(df["e2sfca_health_winter_moderate"].median()), 2),
            "e2sfca_p90": round(float(df["e2sfca_health_winter_moderate"].quantile(0.9)), 2),
        },
        "abi": {
            "total_person_hours_per_year": int(df["abi_total"].sum()),
            "per_capita_person_hours": round(float(df["abi_total"].sum() / df["population"].sum()), 1),
            "school_share_pct": round(float(100.0 * df["abi_school"].sum() / df["abi_total"].sum()), 1),
        },
        "equity_groups": equity_rows,
        "r2_equity_comparison": rpm.to_dict(orient="records"),
        "confidence": {
            c: {
                "n": int((demand_all["confidence"] == c).sum()),
                "population": int(demand_all.loc[demand_all["confidence"] == c, "population"].sum()),
                "mean_old": round(float(df.loc[df["confidence"] == c, "old_score"].mean()), 1) if (df["confidence"] == c).any() else None,
                "mean_eari": round(float(df.loc[df["confidence"] == c, "eari"].mean()), 1) if (df["confidence"] == c).any() else None,
                "mean_access_deficit": round(float(df.loc[df["confidence"] == c, "access_deficit"].mean()), 3) if (df["confidence"] == c).any() else None,
                "mean_seasonal_penalty": round(float(df.loc[df["confidence"] == c, "seasonal_penalty"].mean()), 3) if (df["confidence"] == c).any() else None,
                "mean_capacity_gap": round(float(df.loc[df["confidence"] == c, "capacity_gap"].mean()), 3) if (df["confidence"] == c).any() else None,
            }
            for c in ("high", "medium", "unlocated")
        },
        "top_movers": movers[["douar_code", "commune_fr", "direction", "old_score", "eari", "rank_change"]].round(2).to_dict(orient="records"),
        "top20_changes": top20_changes[
            ["douar_code", "commune_fr", "direction", "old_score", "eari", "seasonal_gap_min", "service_bundle"]
        ].round(2).to_dict(orient="records"),
    }
    summary_name = scoped_name("index_spike_summary", slug)
    (tables / f"{summary_name}.json").write_text(
        json.dumps(json_safe(summary), indent=2, ensure_ascii=False, allow_nan=False), encoding="utf-8"
    )

    plot_points(df, "old_score", f"{province} — ancien score d'isolement",
                maps / scoped_name("index_old", slug), province=province, slug=slug,
                cmap="YlOrRd", vmin=0, vmax=100, label="R1 isolation score (0–100)")
    plot_points(df, "eari", f"{province} — EARI",
                maps / scoped_name("index_eari", slug), province=province, slug=slug,
                cmap="YlOrRd", vmin=0, vmax=100, label="EARI (0–100)")
    plot_points(df, "pct_change", f"{province} — variation de rang EARI",
                maps / scoped_name("index_difference", slug), province=province, slug=slug,
                cmap="RdBu_r", vmin=-50, vmax=50,
                label="Percentile change (positive = EARI ranks more isolated)")
    plot_service_bundle(df, maps / scoped_name("index_service_bundle", slug), province, slug)
    plot_equity_groups(df, maps / scoped_name("index_equity_groups", slug), province, slug)

    print(f"old: mean {summary['old']['mean']} | median {summary['old']['median']} | flag60 {summary['old']['flag_60_n']}")
    print(f"EARI: mean {summary['eari']['mean']} | median {summary['eari']['median']} | top20 threshold {summary['eari']['top20_threshold']}")
    if has_index:
        print(f"Spearman {spearman:.3f} | top20 overlap {top20_overlap}/{k20} | top50 {top50_overlap}/{k50}")
    else:
        print("Index comparison unavailable: old score and EARI are NaN for this province")
    print("\nEquity groups:")
    print(equity_df.to_string(index=False))
    print("\nR2 8M/60 equity comparison:")
    print(rpm.to_string(index=False))
    print(f"\nwrote {tables / f'{summary_name}.json'}")
    print(f"wrote {maps / (scoped_name('index_old', slug) + '.png')}")
    print(f"wrote {maps / (scoped_name('index_eari', slug) + '.png')}")
    print(f"wrote {maps / (scoped_name('index_difference', slug) + '.png')}")


if __name__ == "__main__":
    main()
