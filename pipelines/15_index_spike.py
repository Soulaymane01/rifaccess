#!/usr/bin/env python3
"""Stage 15 — isolation index spike (Chefchaouen pilot).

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

from rifaccess.codes import normalize_douar_code  # noqa: E402
from rifaccess.config import INTERIM_DIR, OUTPUT_DIR, load_parameters  # noqa: E402
from rifaccess.optimize import solve_mclp  # noqa: E402

SERVICE_COLS = {
    "road": "time_road_winter_moderate_min",
    "primary_school": "time_primary_school_winter_moderate_min",
    "college": "time_college_winter_moderate_min",
    "health_centre": "time_health_centre_winter_moderate_min",
    "hospital": "time_hospital_winter_moderate_min",
}

# Access deficit is the base. Seasonality and capacity are additive penalties;
# vulnerability is an amplifier (old R1 logic). An accessible village cannot
# become "isolated" just because it is vulnerable.
EARI_WEIGHTS = {
    "access_deficit": 1.00,
    "seasonal_penalty": 0.20,
    "capacity_gap": 0.10,
}

TRIP_FREQUENCY = {
    "primary_school": 180,  # school days / year [ASSUMPTION]
    "college": 180,
    "health_centre": 2,     # trips / year [ASSUMPTION]
    "hospital": 1,
}

NAVY = "#0B1F33"
TEAL = "#0F766E"
ORANGE = "#EA580C"
AMBER = "#F59E0B"
SLATE = "#64748B"
GREEN = "#059669"
RED = "#DC2626"


def weighted_deficit(df: pd.DataFrame, params: dict) -> pd.Series:
    thresholds = params["thresholds_min"]
    weights = params["isolation"]["weights"]
    deficit = np.zeros(len(df), dtype=float)
    for service, col in SERVICE_COLS.items():
        deficit += float(weights[service]) * np.clip(
            (df[col].to_numpy(dtype=float) - float(thresholds[service]))
            / float(thresholds[service]),
            0.0,
            1.0,
        )
    return pd.Series(deficit, index=df.index)


def child_population(df: pd.DataFrame) -> pd.Series:
    share = df["share_under_15"] / 100.0
    commune_median = df.groupby("commune_code")["share_under_15"].transform("median") / 100.0
    province_median = df["share_under_15"].median() / 100.0
    share = share.fillna(commune_median).fillna(province_median)
    return df["population"].fillna(0.0) * share


def build_metrics(df: pd.DataFrame, params: dict) -> pd.DataFrame:
    out = df.copy()
    thresholds = params["thresholds_min"]
    beta = float(params["isolation"]["beta_vulnerability"])

    out["access_deficit"] = weighted_deficit(out, params)
    out["service_bundle"] = sum(
        (out[col] <= float(thresholds[service])).astype(int)
        for service, col in SERVICE_COLS.items()
    )
    out["service_bundle_gap"] = 1.0 - out["service_bundle"] / 5.0

    out["seasonal_gap_min"] = (
        out["time_health_centre_winter_moderate_min"]
        - out["time_health_centre_summer_min"]
    ).clip(lower=0.0)
    out["seasonal_penalty"] = np.clip(
        out["seasonal_gap_min"] / float(thresholds["health_centre"]), 0.0, 1.0
    )

    e2sfca = out["e2sfca_health_winter_moderate"].fillna(0.0)
    out["capacity_gap"] = 1.0 - e2sfca.rank(pct=True)

    out["need"] = out["vulnerability_pct"].fillna(out["vulnerability_pct"].median())
    out["access_core"] = np.clip(
        EARI_WEIGHTS["access_deficit"] * out["access_deficit"]
        + EARI_WEIGHTS["seasonal_penalty"] * out["seasonal_penalty"]
        + EARI_WEIGHTS["capacity_gap"] * out["capacity_gap"],
        0.0,
        1.0,
    )
    out["eari"] = (
        100.0 * out["access_core"] * (1.0 + beta * out["need"]) / (1.0 + beta)
    )

    # Old index: use the published R1 value and verify the formula.
    out["old_score"] = out["isolation_score_winter_moderate"]
    out["old_recomputed"] = 100.0 * out["access_deficit"] * (1.0 + beta * out["need"]) / (1.0 + beta)
    out["old_flag"] = (out["old_score"] >= 60.0).astype(int)

    out["children"] = child_population(out)
    abi_components = {}
    for service in ("primary_school", "college", "health_centre", "hospital"):
        extra_hours = (out[SERVICE_COLS[service]] - float(thresholds[service])).clip(lower=0.0) / 60.0
        affected = out["children"] if service in ("primary_school", "college") else out["population"]
        abi_components[service] = TRIP_FREQUENCY[service] * affected.fillna(0.0) * extra_hours
    out["abi_school"] = abi_components["primary_school"] + abi_components["college"]
    out["abi_health"] = abi_components["health_centre"] + abi_components["hospital"]
    out["abi_total"] = out["abi_school"] + out["abi_health"]
    out["abi_per_capita"] = out["abi_total"] / out["population"].replace(0, np.nan)

    # Ranks: 1 = most isolated; percentile 0–100, higher = more isolated.
    out["rank_old"] = out["old_score"].rank(ascending=False, method="min").astype(int)
    out["rank_eari"] = out["eari"].rank(ascending=False, method="min").astype(int)
    out["rank_change"] = out["rank_old"] - out["rank_eari"]
    out["pct_old"] = out["old_score"].rank(pct=True) * 100.0
    out["pct_eari"] = out["eari"].rank(pct=True) * 100.0
    out["pct_change"] = out["pct_eari"] - out["pct_old"]

    out["vuln_q5"] = out["need"] >= out["need"].quantile(0.8)
    out["eari_top20"] = out["eari"] >= out["eari"].quantile(0.8)
    out["equity_intersection"] = out["vuln_q5"] & out["eari_top20"]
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


def r2_equity_comparison(df: pd.DataFrame, params: dict) -> pd.DataFrame:
    """Run the 8M/60min portfolio under three equity-group definitions."""
    sites = pd.read_parquet(INTERIM_DIR / "candidate_sites_chefchaouen_scored.parquet")
    sites = sites[sites["near_existing_health"] == 0].reset_index(drop=True)
    matrix = pd.read_parquet(INTERIM_DIR / "chefchaouen_site_douar_times.parquet")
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
    vuln = df["need"].to_numpy(dtype=float)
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
            site_groups=site_groups, max_per_group=1, time_limit_s=10.0,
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
                max_per_group=1, time_limit_s=10.0, **kwargs,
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


def plot_points(df: pd.DataFrame, column: str, title: str, out_path: Path, *, cmap: str = "YlOrRd", vmin=None, vmax=None, label=None):
    communes = gpd.read_file(INTERIM_DIR / "osm" / "tth_communes.gpkg")
    prov = communes[communes["province"].astype(str) == "Chefchaouen"]
    points = gpd.GeoDataFrame(
        df, geometry=gpd.points_from_xy(df["lon"], df["lat"]), crs="EPSG:4326"
    )
    fig, ax = plt.subplots(figsize=(11, 9))
    prov.plot(ax=ax, color="#F8FAFC", edgecolor="#94A3B8", linewidth=0.7)
    sc = points.plot(
        ax=ax, column=column, cmap=cmap, vmin=vmin, vmax=vmax,
        markersize=13, edgecolor="white", linewidth=0.2, legend=True,
        legend_kwds={"shrink": 0.55, "label": label or column},
    )
    ax.set_title(title, fontsize=15, weight="bold", loc="left")
    ax.set_axis_off()
    fig.text(0.01, 0.01, "Chefchaouen pilot · 792 douars · desk-validated", fontsize=8, color=SLATE)
    plt.tight_layout()
    fig.savefig(out_path, dpi=170, bbox_inches="tight")
    plt.close(fig)


def plot_service_bundle(df: pd.DataFrame, out_path: Path):
    communes = gpd.read_file(INTERIM_DIR / "osm" / "tth_communes.gpkg")
    prov = communes[communes["province"].astype(str) == "Chefchaouen"]
    points = gpd.GeoDataFrame(
        df, geometry=gpd.points_from_xy(df["lon"], df["lat"]), crs="EPSG:4326"
    )
    colors = ["#B91C1C", "#DC2626", "#F59E0B", "#84CC16", "#059669", "#047857"]
    cmap = ListedColormap(colors)
    norm = BoundaryNorm(np.arange(-0.5, 6.5, 1), cmap.N)
    fig, ax = plt.subplots(figsize=(11, 9))
    prov.plot(ax=ax, color="#F8FAFC", edgecolor="#94A3B8", linewidth=0.7)
    points.plot(
        ax=ax, column="service_bundle", cmap=cmap, norm=norm,
        markersize=15, edgecolor="white", linewidth=0.2,
    )
    handles = [
        Line2D([0], [0], marker="o", linestyle="", color=colors[i], markersize=8, label=f"{i} of 5")
        for i in range(6)
    ]
    ax.legend(handles=handles, title="Services within threshold", loc="lower left", frameon=True)
    ax.set_title("Service bundle — how many of 5 essential services are within policy thresholds",
                 fontsize=14, weight="bold", loc="left")
    ax.set_axis_off()
    fig.text(0.01, 0.01, "Road 30 · primary 30 · collège 60 · health 60 · hospital 120 min, winter", fontsize=8, color=SLATE)
    plt.tight_layout()
    fig.savefig(out_path, dpi=170, bbox_inches="tight")
    plt.close(fig)


def plot_equity_groups(df: pd.DataFrame, out_path: Path):
    communes = gpd.read_file(INTERIM_DIR / "osm" / "tth_communes.gpkg")
    prov = communes[communes["province"].astype(str) == "Chefchaouen"]
    points = gpd.GeoDataFrame(
        df, geometry=gpd.points_from_xy(df["lon"], df["lat"]), crs="EPSG:4326"
    )
    category = np.select(
        [df["vuln_q5"] & df["eari_top20"], df["eari_top20"], df["vuln_q5"]],
        ["Both", "EARI only", "Vulnerability only"],
        default="Neither",
    )
    points["equity_group"] = category
    colors = {"Both": "#7C3AED", "EARI only": "#0F766E", "Vulnerability only": "#EA580C", "Neither": "#CBD5E1"}
    fig, ax = plt.subplots(figsize=(11, 9))
    prov.plot(ax=ax, color="#F8FAFC", edgecolor="#94A3B8", linewidth=0.7)
    for name, color in colors.items():
        sub = points[points["equity_group"] == name]
        if len(sub):
            sub.plot(ax=ax, color=color, markersize=16 if name != "Neither" else 7,
                     edgecolor="white" if name != "Neither" else "none", linewidth=0.2, label=f"{name} ({len(sub)})")
    ax.legend(loc="lower left", title="Equity group", frameon=True)
    ax.set_title("Equity group alternatives — vulnerability Q5 vs EARI top 20%",
                 fontsize=14, weight="bold", loc="left")
    ax.set_axis_off()
    fig.text(0.01, 0.01, "Intersection = high vulnerability AND high EARI; recommended for the R2 equity constraint.", fontsize=8, color=SLATE)
    plt.tight_layout()
    fig.savefig(out_path, dpi=170, bbox_inches="tight")
    plt.close(fig)


def main() -> None:
    params = load_parameters()
    tables = OUTPUT_DIR / "tables"
    maps = OUTPUT_DIR / "maps"
    tables.mkdir(parents=True, exist_ok=True)
    maps.mkdir(parents=True, exist_ok=True)

    demand = pd.read_parquet(INTERIM_DIR / "douars_access_chefchaouen.parquet")
    demand["douar_code"] = normalize_douar_code(demand["douar_code"])
    demand["commune_code"] = demand["commune_code"].astype(str)
    demand = demand.sort_values("douar_code").reset_index(drop=True)

    df = build_metrics(demand, params)

    # Core comparison
    old_max_diff = float((df["old_score"] - df["old_recomputed"]).abs().max())
    spearman = float(df["old_score"].corr(df["eari"], method="spearman"))
    pearson = float(df["old_score"].corr(df["eari"]))
    top20_overlap = len(
        set(df.nlargest(20, "old_score")["douar_code"])
        & set(df.nlargest(20, "eari")["douar_code"])
    )
    top50_overlap = len(
        set(df.nlargest(50, "old_score")["douar_code"])
        & set(df.nlargest(50, "eari")["douar_code"])
    )
    top20pct_overlap = len(
        set(df[df["old_top20"]]["douar_code"])
        & set(df[df["eari_top20"]]["douar_code"])
    )

    equity_rows = [
        group_row(df, df["vuln_q5"], "Vulnerability Q5 (current)"),
        group_row(df, df["eari_top20"], "EARI top 20%"),
        group_row(df, df["equity_intersection"], "Vulnerability ∩ EARI"),
    ]
    equity_df = pd.DataFrame(equity_rows)
    equity_df.to_csv(tables / "index_equity_groups.csv", index=False, encoding="utf-8-sig")

    rpm = r2_equity_comparison(df, params)
    rpm.to_csv(tables / "index_r2_equity_comparison.csv", index=False, encoding="utf-8-sig")

    df["top20_status"] = np.select(
        [
            df["old_top20"] & df["eari_top20"],
            df["eari_top20"] & ~df["old_top20"],
            df["old_top20"] & ~df["eari_top20"],
        ],
        ["Stayed", "Entered", "Left"],
        default="Outside",
    )
    top20_changes = df[df["top20_status"].isin(["Entered", "Left"])].copy()
    top20_changes["direction"] = np.where(
        top20_changes["top20_status"] == "Entered",
        "Entered the EARI top 20%",
        "Left the EARI top 20%",
    )
    top20_changes = top20_changes.sort_values("rank_change", ascending=False)
    top20_changes[
        ["douar_code", "commune_fr", "direction", "population", "confidence",
         "old_score", "eari", "rank_old", "rank_eari", "rank_change",
         "service_bundle", "seasonal_gap_min", "need", "abi_total"]
    ].to_csv(tables / "index_top20_changes.csv", index=False, encoding="utf-8-sig")

    movers = pd.concat([
        df[(df["old_score"] >= 20) | (df["eari"] >= 20)]
        .nlargest(8, "rank_change")
        .assign(direction="New index ranks more isolated"),
        df[(df["old_score"] >= 20) | (df["eari"] >= 20)]
        .nsmallest(8, "rank_change")
        .assign(direction="New index ranks less isolated"),
    ], ignore_index=True)
    movers_cols = [
        "douar_code", "commune_fr", "direction", "population", "confidence",
        "old_score", "eari", "rank_old", "rank_eari", "rank_change",
        "service_bundle", "seasonal_gap_min", "need", "abi_total",
    ]
    movers[movers_cols].to_csv(tables / "index_spike_top_movers.csv", index=False, encoding="utf-8-sig")

    df.to_csv(tables / "index_spike_douars.csv", index=False, encoding="utf-8-sig")

    summary = {
        "pilot": "Chefchaouen",
        "n_douars": int(len(df)),
        "population": int(df["population"].sum()),
        "weights": EARI_WEIGHTS,
        "trip_frequency": TRIP_FREQUENCY,
        "old_recomputed_max_abs_diff": round(old_max_diff, 4),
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
            "spearman": round(spearman, 3),
            "pearson": round(pearson, 3),
            "top20_overlap": int(top20_overlap),
            "top50_overlap": int(top50_overlap),
            "top20pct_overlap": int(top20pct_overlap),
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
                "n": int((df["confidence"] == c).sum()),
                "mean_old": round(float(df.loc[df["confidence"] == c, "old_score"].mean()), 1),
                "mean_eari": round(float(df.loc[df["confidence"] == c, "eari"].mean()), 1),
                "mean_access_deficit": round(float(df.loc[df["confidence"] == c, "access_deficit"].mean()), 3),
                "mean_seasonal_penalty": round(float(df.loc[df["confidence"] == c, "seasonal_penalty"].mean()), 3),
                "mean_capacity_gap": round(float(df.loc[df["confidence"] == c, "capacity_gap"].mean()), 3),
            }
            for c in ("high", "medium", "low")
        },
        "top_movers": movers[["douar_code", "commune_fr", "direction", "old_score", "eari", "rank_change"]].round(2).to_dict(orient="records"),
        "top20_changes": top20_changes[
            ["douar_code", "commune_fr", "direction", "old_score", "eari", "seasonal_gap_min", "service_bundle"]
        ].round(2).to_dict(orient="records"),
    }
    (tables / "index_spike_summary.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    plot_points(df, "old_score", "Old isolation score — time deficit + vulnerability",
                maps / "index_old.png", cmap="YlOrRd", vmin=0, vmax=100,
                label="R1 isolation score (0–100)")
    plot_points(df, "eari", "EARI — access + seasonality + capacity + need",
                maps / "index_eari.png", cmap="YlOrRd", vmin=0, vmax=100,
                label="EARI (0–100)")
    plot_points(df, "pct_change", "Rank change — EARI vs old index (percentile points)",
                maps / "index_difference.png", cmap="RdBu_r", vmin=-50, vmax=50,
                label="Percentile change (positive = EARI ranks more isolated)")
    plot_service_bundle(df, maps / "index_service_bundle.png")
    plot_equity_groups(df, maps / "index_equity_groups.png")

    print(f"old: mean {summary['old']['mean']} | median {summary['old']['median']} | flag60 {summary['old']['flag_60_n']}")
    print(f"EARI: mean {summary['eari']['mean']} | median {summary['eari']['median']} | top20 threshold {summary['eari']['top20_threshold']}")
    print(f"Spearman {spearman:.3f} | top20 overlap {top20_overlap}/20 | top50 {top50_overlap}/50")
    print("\nEquity groups:")
    print(equity_df.to_string(index=False))
    print("\nR2 8M/60 equity comparison:")
    print(rpm.to_string(index=False))
    print(f"\nwrote {tables / 'index_spike_summary.json'}")
    print(f"wrote {maps / 'index_old.png'}")
    print(f"wrote {maps / 'index_eari.png'}")
    print(f"wrote {maps / 'index_difference.png'}")


if __name__ == "__main__":
    main()
