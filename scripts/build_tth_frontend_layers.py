#!/usr/bin/env python3
"""Build the frontend layers for the full Tanger-Tétouan-Al Hoceima region.

Inputs are the eight province handoff packages in ``output/handoff`` and the
Geo/ML interim files in ``data/interim``. Outputs go to ``dashboard/data`` so
that ``scripts/sync-data.mjs`` copies them to ``public/data/layers``.

Run from the repository root:

    .venv/bin/python scripts/build_tth_frontend_layers.py

The Chefchaouen-only route geometries, access rasters and pilot maps are left
untouched; this script only replaces the layers that must become TTH-wide.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "dashboard" / "data"
TTH_OUT = OUT / "tth"
HANDOFF = ROOT / "output" / "handoff"
INTERIM = ROOT / "data" / "interim"
TABLES = ROOT / "output" / "tables"

import sys

sys.path.insert(0, str(ROOT / "src"))
from rifaccess.scaling import TTH_PROVINCES, PILOT_SLUG, province_slug  # noqa: E402


def province_dir(province: str) -> Path:
    slug = province_slug(province)
    return HANDOFF if slug == PILOT_SLUG else HANDOFF / slug


def read_province_csv(province: str, filename: str) -> pd.DataFrame | None:
    path = province_dir(province) / filename
    if not path.exists():
        print(f"  [skip] {province}: missing {path.relative_to(ROOT)}")
        return None
    df = pd.read_csv(path, dtype={"douar_code": str, "commune_code": str})
    df["province"] = province
    return df


def normalize_douar(series: pd.Series) -> pd.Series:
    return series.astype(str).str.split(".").str[0].str.strip().str.zfill(13)


def normalize_commune(series: pd.Series) -> pd.Series:
    return series.astype(str).str.split(".").str[0].str.strip()


def concat_handoff(filename: str) -> pd.DataFrame:
    frames = []
    for province in TTH_PROVINCES:
        df = read_province_csv(province, filename)
        if df is not None and not df.empty:
            frames.append(df)
    if not frames:
        raise SystemExit(f"No {filename} found in output/handoff")
    return pd.concat(frames, ignore_index=True)


def write_csv(df: pd.DataFrame, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(path, index=False, encoding="utf-8")
    print(f"  wrote {path.relative_to(ROOT)} ({len(df)} rows, {path.stat().st_size / 1e6:.2f} MB)")


def round_coords(obj, ndigits: int = 5):
    if isinstance(obj, dict):
        return {k: round_coords(v, ndigits) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [round_coords(x, ndigits) for x in obj]
    if isinstance(obj, float):
        return round(obj, ndigits)
    return obj


def safe_round(value, digits: int = 2):
    """JSON-safe rounding for aggregates that may be empty."""
    try:
        x = float(value)
    except (TypeError, ValueError):
        return None
    return round(x, digits) if np.isfinite(x) else None


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    TTH_OUT.mkdir(parents=True, exist_ok=True)

    print("1. R1 villages / communes")
    villages = concat_handoff("r1_villages.csv")
    villages["douar_code"] = normalize_douar(villages["douar_code"])
    villages["commune_code"] = normalize_commune(villages["commune_code"])
    if "eari" in villages:
        villages["regional_eari_rank"] = villages["eari"].rank(method="min", ascending=False).astype("Int64")
    if "isolation_score_winter" in villages:
        villages["regional_isolation_rank"] = villages["isolation_score_winter"].rank(method="min", ascending=False).astype("Int64")
    if "school_eari" in villages:
        villages["regional_school_eari_rank"] = villages["school_eari"].rank(method="min", ascending=False).astype("Int64")

    communes = concat_handoff("r1_communes.csv")
    communes["commune_code"] = normalize_commune(communes["commune_code"])
    if "mean_eari" in communes:
        communes["regional_priority_rank"] = communes["mean_eari"].rank(method="min", ascending=False).astype("Int64")

    write_csv(villages, TTH_OUT / "r1_villages.csv")
    write_csv(communes, TTH_OUT / "r1_communes.csv")

    print("2. Scenario and school tables")
    plans = concat_handoff("r2_plans.csv")
    sites = concat_handoff("r2_sites.csv")
    school_plans = concat_handoff("school_plans.csv")
    school_sites = concat_handoff("school_sites.csv")
    write_csv(plans, TTH_OUT / "r2_plans.csv")
    write_csv(sites, TTH_OUT / "r2_sites.csv")
    write_csv(school_plans, TTH_OUT / "school_plans.csv")
    write_csv(school_sites, TTH_OUT / "school_sites.csv")

    print("3. Seasonal times, walk/drive legs and severe summary")
    season_frames, leg_frames = [], []
    for province in TTH_PROVINCES:
        slug = province_slug(province)
        path = INTERIM / f"douars_access_{slug}.parquet"
        if not path.exists():
            print(f"  [skip] {province}: missing {path.name}")
            continue
        d = pd.read_parquet(path)
        d["douar_code"] = normalize_douar(d["douar_code"])
        season_frames.append(pd.DataFrame({
            "douar_code": d["douar_code"],
            "health_severe_min": d["time_health_centre_winter_severe_min"],
            "hospital_summer_min": d["time_hospital_summer_min"],
            "hospital_severe_min": d["time_hospital_winter_severe_min"],
            "school_summer_min": d["time_primary_school_summer_min"],
            "school_severe_min": d["time_primary_school_winter_severe_min"],
            "college_summer_min": d["time_college_summer_min"],
            "college_severe_min": d["time_college_winter_severe_min"],
            "road_summer_min": d["time_road_summer_min"],
            "road_severe_min": d["time_road_winter_severe_min"],
        }))
        leg_frames.append(pd.DataFrame({
            "douar_code": d["douar_code"],
            "walk_winter_min": d["leg1_walk_health_winter_moderate_min"],
            "drive_winter_min": d["leg2_drive_health_winter_moderate_min"],
            "walk_summer_min": d["leg1_walk_health_summer_min"],
            "drive_summer_min": d["leg2_drive_health_summer_min"],
        }))
    season_times = pd.concat(season_frames, ignore_index=True)
    legs = pd.concat(leg_frames, ignore_index=True)
    write_csv(season_times, OUT / "season_times.csv")
    write_csv(legs, OUT / "health_legs.csv")

    located = villages[pd.to_numeric(villages["lat"], errors="coerce").notna() & pd.to_numeric(villages["lon"], errors="coerce").notna()].copy()
    pop = pd.to_numeric(located["population"], errors="coerce").fillna(0)
    def beyond(col: str, threshold: float) -> int:
        values = pd.to_numeric(located[col], errors="coerce")
        return int(pop[(values > threshold).fillna(False)].sum()) if col in located else 0
    severe_summary = {
        "source": "data/interim/douars_access_<province>.parquet — 8 TTH provinces",
        "pop_beyond_60": {
            "summer": beyond("time_health_summer_min", 60),
            "winter": beyond("time_health_winter_min", 60),
            "severe": beyond("health_severe_min", 60) if "health_severe_min" in located else 0,
        },
        "pop_total": int(pop.sum()),
        "hospital_beyond_120": {
            "winter": beyond("time_hospital_winter_min", 120),
            "severe": beyond("hospital_severe_min", 120) if "hospital_severe_min" in located else 0,
        },
    }
    # The severe time is not in r1_villages; merge it from the season table.
    severe_times = season_times.set_index("douar_code")
    located = located.join(severe_times[["health_severe_min", "hospital_severe_min"]], on="douar_code")
    pop = pd.to_numeric(located["population"], errors="coerce").fillna(0)
    severe_summary["pop_beyond_60"]["severe"] = int(pop[(pd.to_numeric(located["health_severe_min"], errors="coerce") > 60).fillna(False)].sum())
    severe_summary["hospital_beyond_120"]["severe"] = int(pop[(pd.to_numeric(located["hospital_severe_min"], errors="coerce") > 120).fillna(False)].sum())
    commune_col = "commune_name_fr" if "commune_name_fr" in located else "commune_fr"
    top = (
        located.assign(_beyond=pd.to_numeric(located["time_health_winter_min"], errors="coerce") > 60)
        .groupby(commune_col, dropna=False)
        .apply(lambda g: int(pd.to_numeric(g.loc[g["_beyond"], "population"], errors="coerce").fillna(0).sum()), include_groups=False)
        .sort_values(ascending=False)
        .head(5)
    )
    severe_summary["top_communes_extra"] = [[str(k), int(v)] for k, v in top.items()]
    (OUT / "severe_summary.json").write_text(json.dumps(severe_summary, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"  wrote {OUT / 'severe_summary.json'}")

    print("4. Commune polygons and facilities")
    communes_gdf = gpd.read_file(INTERIM / "osm" / "tth_communes.gpkg").to_crs("EPSG:4326")
    r1_codes = set(communes["commune_code"].astype(str))
    commune_features = []
    for row in communes_gdf.itertuples():
        if row.geometry is None or row.geometry.is_empty:
            continue
        geom = row.geometry.simplify(0.0004, preserve_topology=True)
        code = str(row.commune_code)
        commune_features.append({
            "type": "Feature",
            "geometry": round_coords(geom.__geo_interface__),
            "properties": {
                "commune_code": code,
                "commune_name_fr": row.commune_name_fr,
                "province": row.province,
                "commune_type": getattr(row, "commune_type", None),
                "in_pilot": code in r1_codes,
            },
        })
    (OUT / "communes.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": commune_features}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"  wrote {OUT / 'communes.geojson'} ({len(commune_features)} features, {(OUT / 'communes.geojson').stat().st_size / 1e6:.2f} MB)")

    fac = gpd.read_parquet(INTERIM / "facilities_tth.parquet")
    fac = fac[fac.geometry.notna() & ~fac.geometry.is_empty].copy()
    name_by_code = dict(zip(communes_gdf["commune_code"].astype(str), communes_gdf["commune_name_fr"]))
    fac_features = []
    for row in fac.itertuples():
        x, y = row.geometry.x, row.geometry.y
        code = str(row.commune_code)
        fac_features.append({
            "type": "Feature",
            "geometry": {"type": "Point", "coordinates": [round(x, 5), round(y, 5)]},
            "properties": {
                "facility_id": str(row.facility_id),
                "name": getattr(row, "name", None),
                "type": getattr(row, "type", None),
                "commune_code": code,
                "commune_name_fr": name_by_code.get(code),
                "province": getattr(row, "province", None),
                "source": getattr(row, "source", None),
                "confidence": None if pd.isna(getattr(row, "confidence", np.nan)) else float(row.confidence),
            },
        })
    (OUT / "facilities.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": fac_features}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"  wrote {OUT / 'facilities.geojson'} ({len(fac_features)} features, {(OUT / 'facilities.geojson').stat().st_size / 1e6:.2f} MB)")

    print("5. Candidate-site constraints")
    constraint_frames = []
    for province in TTH_PROVINCES:
        slug = province_slug(province)
        path = INTERIM / f"candidate_sites_constraints_{slug}.csv"
        if not path.exists():
            print(f"  [skip] {province}: missing {path.name}")
            continue
        c = pd.read_csv(path)
        c["province"] = province
        constraint_frames.append(c)
    constraints = pd.concat(constraint_frames, ignore_index=True)
    write_csv(constraints, OUT / "site_constraints.csv")

    print("6. TTH manifest headline")
    located = villages[pd.to_numeric(villages["lat"], errors="coerce").notna() & pd.to_numeric(villages["lon"], errors="coerce").notna()].copy()
    located_pop = pd.to_numeric(located["population"], errors="coerce").fillna(0)
    all_pop = pd.to_numeric(villages["population"], errors="coerce").fillna(0)
    high = located[located["geolocation_confidence"].astype(str).str.lower() == "high"]
    high_pop = pd.to_numeric(high["population"], errors="coerce").fillna(0)

    def weighted_pct(frame: pd.DataFrame, flag: str, weights: pd.Series) -> float:
        valid = pd.to_numeric(frame[flag], errors="coerce").fillna(0) == 1
        w = weights[valid].sum()
        return float(100 * w / weights.sum()) if weights.sum() else 0.0

    eari = pd.to_numeric(located["eari"], errors="coerce")
    school_eari = pd.to_numeric(located["school_eari"], errors="coerce")
    children = pd.to_numeric(located["primary_age_population"], errors="coerce").fillna(0)
    school_time = pd.to_numeric(located["time_primary_school_winter_min"], errors="coerce")
    school_near = children[(school_time <= 30).fillna(False)].sum()
    eq_health = located["equity_intersection"].fillna(0).astype(int) == 1
    eq_school = located["school_equity_intersection"].fillna(0).astype(int) == 1

    m1 = pd.read_csv(TABLES / "m1_predictions_tth.csv", dtype={"douar_code": str})
    m1 = m1[pd.to_numeric(m1["y_true_winter_health_min"], errors="coerce").notna()].copy()
    y = pd.to_numeric(m1["y_true_winter_health_min"], errors="coerce")
    p = pd.to_numeric(m1["m1_pred_cv"], errors="coerce")
    m1_mae = float(np.mean(np.abs(y - p)))
    m1_r2 = float(1 - np.sum((y - p) ** 2) / np.sum((y - y.mean()) ** 2))
    q10 = pd.to_numeric(m1["m1_q10_cv"], errors="coerce")
    q90 = pd.to_numeric(m1["m1_q90_cv"], errors="coerce")
    m1_cov = float(np.mean((y >= q10) & (y <= q90)))
    m1_high = m1[m1["confidence"].astype(str).str.lower() == "high"]
    yh = pd.to_numeric(m1_high["y_true_winter_health_min"], errors="coerce")
    ph = pd.to_numeric(m1_high["m1_pred_cv"], errors="coerce")
    m1_mae_high = float(np.mean(np.abs(yh - ph))) if len(yh) else m1_mae

    province_pop = communes.groupby("province")["population_located"].sum().astype(float) if "population_located" in communes else pd.Series(dtype=float)
    province_children = communes.groupby("province")["primary_age_population"].sum().astype(float) if "primary_age_population" in communes else pd.Series(dtype=float)

    def aggregate_plans(plans_df: pd.DataFrame, budget: float, threshold: int, weights: pd.Series, reached: str, vulnerable: str, sites_col: str = "sites_selected") -> dict:
        out = {}
        for objective in ("efficient", "balanced", "equity_first"):
            sub = plans_df[
                (plans_df["objective"] == objective)
                & (pd.to_numeric(plans_df["budget_mad"], errors="coerce") == budget)
                & (pd.to_numeric(plans_df["threshold_min"], errors="coerce") == threshold)
            ]
            if sub.empty:
                continue
            w = pd.to_numeric(sub["province"].map(weights), errors="coerce").fillna(0)
            before = pd.to_numeric(sub["coverage_before_pct"], errors="coerce")
            after = pd.to_numeric(sub["coverage_after_pct"], errors="coerce")
            out[objective] = {
                "sites": int(pd.to_numeric(sub[sites_col], errors="coerce").fillna(0).sum()),
                "coverage_gain_pp": float((after - before).mul(w).sum() / w.sum()) if w.sum() else 0.0,
                "people_reached": int(pd.to_numeric(sub[reached], errors="coerce").fillna(0).sum()),
                "vulnerable_newly_covered": int(pd.to_numeric(sub[vulnerable], errors="coerce").fillna(0).sum()),
                "selected_site_ids": ";".join(str(x) for x in sub["selected_site_ids"].dropna() if str(x)) or None,
            }
        return out

    manifest = {
        "schema_version": "1.6.0",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "province": "Tanger-Tétouan-Al Hoceima",
        "crs": "EPSG:4326 for lat/lon; times in minutes; costs in MAD",
        "scope": "TTH",
        "files": {
            "r1_villages.csv": {"rows": len(villages), "columns": list(villages.columns)},
            "r1_communes.csv": {"rows": len(communes), "columns": list(communes.columns)},
            "r2_plans.csv": {"rows": len(plans), "columns": list(plans.columns)},
            "r2_sites.csv": {"rows": len(sites), "columns": list(sites.columns)},
            "school_plans.csv": {"rows": len(school_plans), "columns": list(school_plans.columns)},
            "school_sites.csv": {"rows": len(school_sites), "columns": list(school_sites.columns)},
        },
        "headline": {
            "r1_douars_total": int(len(villages)),
            "r1_douars_located": int(len(located)),
            "r1_douars_unlocated": int(len(villages) - len(located)),
            "r1_population_total": int(all_pop.sum()),
            "r1_population_unlocated": int(all_pop.sum() - located_pop.sum()),
            "r1_gap_winter_all_pp": round(weighted_pct(located, "rai_classic", located_pop) - weighted_pct(located, "rai_time_winter", located_pop), 1),
            "r1_gap_winter_high_confidence_pp": round(weighted_pct(high, "rai_classic", high_pop) - weighted_pct(high, "rai_time_winter", high_pop), 1),
            "m1_mae_all_min": round(m1_mae, 1),
            "m1_mae_high_min": round(m1_mae_high, 1),
            "m1_r2_all": round(m1_r2, 2),
            "m1_interval_80_coverage": round(m1_cov, 2),
            "r2_binding_threshold_min": 60,
            "r2_demand_confidence": "all",
            "r2_equity_group": "vulnerability_intersection_eari",
            "r1_eari": {
                "mean": safe_round(eari.mean(), 2),
                "median": safe_round(eari.median(), 2),
                "top20_douars": int((located["eari_top20"].fillna(0) == 1).sum()),
                "equity_intersection_douars": int(eq_health.sum()),
                "equity_intersection_population": int(located_pop[eq_health].sum()),
            },
            "r1_school_eari": {
                "mean": safe_round(school_eari.mean(), 2),
                "top20_douars": int((located["school_eari_top20"].fillna(0) == 1).sum()),
                "equity_intersection_douars": int(eq_school.sum()),
                "equity_intersection_population": int(located_pop[eq_school].sum()),
                "equity_intersection_children": int(children[eq_school].sum()),
            },
            "r2_plans_total": int(len(plans)),
            "r2_base_8m_60min": aggregate_plans(plans, 8_000_000, 60, province_pop, "people_reached", "most_vulnerable_newly_covered"),
            "school": {
                "baseline_primary_age_coverage_30min_pct": round(float(100 * school_near / children.sum()), 1) if children.sum() else 0.0,
                "children_beyond_30min": int(children.sum() - school_near),
                "binding_threshold_min": 30,
                "demand_confidence": "all",
                "equity_group": "primary_age_intersection_school_eari",
                "equity_group_children": int(children[eq_school].sum()),
                "base_4m_30min": aggregate_plans(school_plans, 4_000_000, 30, province_children, "children_reached", "vulnerable_children_newly_covered"),
            },
        },
        "provinces": {
            p: {
                "douars": int(len(g)),
                "douars_located": int(len(g[pd.to_numeric(g["lat"], errors="coerce").notna() & pd.to_numeric(g["lon"], errors="coerce").notna()])),
                "population": int(pd.to_numeric(g["population"], errors="coerce").fillna(0).sum()),
            }
            for p, g in villages.groupby("province")
        },
        "caveats": [
            "desk validation only; no field visits or interviews",
            "M1 is a GIS surrogate, not ground truth; medium-confidence geolocation is not decision-grade",
            "unlocated douars keep blank access/EARI/ABI fields; they are counted, not imputed",
            "the 7 new provinces use the same Stage 05 two-leg access engine, but only Chefchaouen has the historical route geometries and access raster",
            "selected sites are options under a stated scenario, not a fixed recommendation",
        ],
    }
    (TTH_OUT / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"  wrote {TTH_OUT / 'manifest.json'}")

    print("\nSummary")
    print(f"  provinces: {villages['province'].nunique()}")
    print(f"  villages: {len(villages)} total, {len(located)} located, {len(villages) - len(located)} unlocated")
    print(f"  communes: {len(communes)} R1 rural")
    print(f"  plans: {len(plans)} health, {len(school_plans)} school")
    print(f"  sites: {len(sites)} health, {len(school_sites)} school")
    print(f"  facilities: {len(fac_features)} located")
    print(f"  constraints: {len(constraints)} sites")


if __name__ == "__main__":
    main()
