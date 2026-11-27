"""Router for R2 optimization scenarios and facility site placement."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Optional
import numpy as np
import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import text
from sqlalchemy.orm import Session

from api.deps import get_db
from api.schemas.douar import GeometryPoint
from api.schemas.scenario import (
    R2PlanDetail,
    R2PlanListResponse,
    R2PlanSummary,
    R2SiteFeature,
    R2SiteProperties,
    SolveRequest,
)
from rifaccess.config import INTERIM_DIR, OUTPUT_DIR, load_parameters
from rifaccess.constraints import FLAG_COLUMNS, apply_constraint_policy
from rifaccess.optimize import solve_mclp

router = APIRouter(prefix="/scenarios", tags=["Scenarios (R2 Optimization)"])


@router.get("", response_model=R2PlanListResponse)
def list_scenarios(
    budget_mad: Optional[float] = Query(None, description="Filter by budget (e.g. 4000000, 8000000, 12000000)"),
    threshold_min: Optional[int] = Query(None, description="Filter by service threshold in minutes (60, 90, 120)"),
    objective: Optional[str] = Query(None, description="Filter by objective: 'efficient', 'balanced', 'equity_first'"),
    province: Optional[str] = Query(None, description="Filter by target province"),
    db: Session = Depends(get_db),
) -> R2PlanListResponse:
    """List precomputed R2 investment scenarios with equity, cost, and coverage metrics."""
    where_clauses = ["1=1"]
    params: dict = {}

    if budget_mad is not None:
        where_clauses.append("p.budget_mad = :budget_mad")
        params["budget_mad"] = budget_mad
    if threshold_min is not None:
        where_clauses.append("p.threshold_min = :threshold_min")
        params["threshold_min"] = threshold_min
    if objective:
        where_clauses.append("LOWER(p.objective) = LOWER(:objective)")
        params["objective"] = objective
    if province:
        where_clauses.append("LOWER(p.province) = LOWER(:province)")
        params["province"] = province

    where_sql = " AND ".join(where_clauses)

    query = text(f"""
        SELECT 
            p.plan_id,
            p.objective,
            p.demand_confidence,
            p.equity_group,
            p.display_name,
            p.budget_mad,
            p.threshold_min,
            p.sites_selected,
            p.cost_used_mad,
            p.coverage_before_pct,
            p.coverage_after_pct,
            p.coverage_gain_pp,
            p.people_reached,
            p.cost_per_person_mad,
            p.uncovered_pop_before,
            p.uncovered_pop_after,
            p.most_vulnerable_before_pct,
            p.most_vulnerable_after_pct,
            p.most_vulnerable_newly_covered,
            p.mean_time_before_min,
            p.mean_time_after_min,
            p.selected_site_ids,
            p.selected_communes,
            p.status,
            p.province
        FROM r2_plans p
        WHERE {where_sql}
        ORDER BY p.budget_mad, p.threshold_min, p.objective
    """)

    rows = db.execute(query, params).fetchall()

    plans = [
        R2PlanSummary(
            plan_id=r.plan_id,
            objective=r.objective,
            demand_confidence=getattr(r, "demand_confidence", None),
            equity_group=getattr(r, "equity_group", None),
            display_name=r.display_name,
            budget_mad=r.budget_mad,
            threshold_min=r.threshold_min,
            sites_selected=r.sites_selected,
            cost_used_mad=r.cost_used_mad,
            coverage_before_pct=r.coverage_before_pct,
            coverage_after_pct=r.coverage_after_pct,
            coverage_gain_pp=r.coverage_gain_pp,
            people_reached=r.people_reached,
            cost_per_person_mad=r.cost_per_person_mad,
            uncovered_pop_before=r.uncovered_pop_before,
            uncovered_pop_after=r.uncovered_pop_after,
            most_vulnerable_before_pct=r.most_vulnerable_before_pct,
            most_vulnerable_after_pct=r.most_vulnerable_after_pct,
            most_vulnerable_newly_covered=r.most_vulnerable_newly_covered,
            mean_time_before_min=r.mean_time_before_min,
            mean_time_after_min=r.mean_time_after_min,
            selected_site_ids=r.selected_site_ids,
            selected_communes=r.selected_communes,
            status=r.status,
            province=r.province,
        )
        for r in rows
    ]

    return R2PlanListResponse(
        total_count=len(plans),
        plans=plans,
    )


@router.get("/{plan_id}", response_model=R2PlanDetail)
def get_scenario(
    plan_id: str,
    db: Session = Depends(get_db),
) -> R2PlanDetail:
    """Retrieve details and selected facility site coordinates for a specific plan."""
    query_plan = text("""
        SELECT 
            p.plan_id,
            p.objective,
            p.demand_confidence,
            p.equity_group,
            p.display_name,
            p.budget_mad,
            p.threshold_min,
            p.sites_selected,
            p.cost_used_mad,
            p.coverage_before_pct,
            p.coverage_after_pct,
            p.coverage_gain_pp,
            p.people_reached,
            p.cost_per_person_mad,
            p.uncovered_pop_before,
            p.uncovered_pop_after,
            p.most_vulnerable_before_pct,
            p.most_vulnerable_after_pct,
            p.most_vulnerable_newly_covered,
            p.mean_time_before_min,
            p.mean_time_after_min,
            p.selected_site_ids,
            p.selected_communes,
            p.status,
            p.province
        FROM r2_plans p
        WHERE p.plan_id = :plan_id
        LIMIT 1
    """)

    plan_row = db.execute(query_plan, {"plan_id": plan_id.strip()}).fetchone()
    if not plan_row:
        raise HTTPException(
            status_code=404,
            detail=f"Scenario '{plan_id}' not found.",
        )

    # Fetch selected sites for this plan
    query_sites = text("""
        SELECT 
            s.plan_id,
            s.site_id,
            s.commune_code,
            s.commune_name_fr,
            s.suitability,
            s.cost_mad,
            s.constraint_status,
            s.in_protected_area_osm,
            s.in_forest_osm,
            s.flood_zone_100yr_jrc,
            s.flood_zone_500yr_jrc,
            s.dist_river_m,
            s.province,
            s.lon,
            s.lat,
            ST_AsGeoJSON(s.geometry) AS geom_json
        FROM r2_sites s
        WHERE s.plan_id = :plan_id
        ORDER BY s.site_id
    """)
    site_rows = db.execute(query_sites, {"plan_id": plan_id.strip()}).fetchall()

    site_features = []
    for s in site_rows:
        geom_data = json.loads(s.geom_json) if s.geom_json else {"type": "Point", "coordinates": [s.lon, s.lat]}
        site_features.append(
            R2SiteFeature(
                id=s.site_id,
                geometry=GeometryPoint(**geom_data),
                properties=R2SiteProperties(
                    site_id=s.site_id,
                    plan_id=s.plan_id,
                    commune_code=s.commune_code,
                    commune_name_fr=s.commune_name_fr,
                    suitability=s.suitability,
                    cost_mad=s.cost_mad,
                    constraint_status=getattr(s, "constraint_status", None),
                    in_protected_area_osm=getattr(s, "in_protected_area_osm", None),
                    in_forest_osm=getattr(s, "in_forest_osm", None),
                    flood_zone_100yr_jrc=getattr(s, "flood_zone_100yr_jrc", None),
                    flood_zone_500yr_jrc=getattr(s, "flood_zone_500yr_jrc", None),
                    dist_river_m=getattr(s, "dist_river_m", None),
                    province=s.province,
                ),
            )
        )

    return R2PlanDetail(
        plan_id=plan_row.plan_id,
        objective=plan_row.objective,
        demand_confidence=getattr(plan_row, "demand_confidence", None),
        equity_group=getattr(plan_row, "equity_group", None),
        display_name=plan_row.display_name,
        budget_mad=plan_row.budget_mad,
        threshold_min=plan_row.threshold_min,
        sites_selected=plan_row.sites_selected,
        cost_used_mad=plan_row.cost_used_mad,
        coverage_before_pct=plan_row.coverage_before_pct,
        coverage_after_pct=plan_row.coverage_after_pct,
        coverage_gain_pp=plan_row.coverage_gain_pp,
        people_reached=plan_row.people_reached,
        cost_per_person_mad=plan_row.cost_per_person_mad,
        uncovered_pop_before=plan_row.uncovered_pop_before,
        uncovered_pop_after=plan_row.uncovered_pop_after,
        most_vulnerable_before_pct=plan_row.most_vulnerable_before_pct,
        most_vulnerable_after_pct=plan_row.most_vulnerable_after_pct,
        most_vulnerable_newly_covered=plan_row.most_vulnerable_newly_covered,
        mean_time_before_min=plan_row.mean_time_before_min,
        mean_time_after_min=plan_row.mean_time_after_min,
        selected_site_ids=plan_row.selected_site_ids,
        selected_communes=plan_row.selected_communes,
        status=plan_row.status,
        province=plan_row.province,
        sites=site_features,
    )


def _load_candidate_sites() -> pd.DataFrame:
    """Load feasible candidate sites with the Stage 05c constraints applied."""
    scored_pq = INTERIM_DIR / "candidate_sites_chefchaouen_scored.parquet"
    if scored_pq.exists():
        sites = pd.read_parquet(scored_pq)
    else:
        sites_csv = OUTPUT_DIR / "tables" / "m2_suitability_sites.csv"
        if not sites_csv.exists():
            raise HTTPException(
                status_code=503,
                detail="Candidate sites table not found (expected m2_suitability_sites.csv).",
            )
        sites = pd.read_csv(sites_csv, dtype={"commune_code": str})

    if "near_existing_health" in sites.columns:
        sites = sites[sites["near_existing_health"] == 0].copy()

    if "eligible_for_r2" not in sites.columns:
        constraints_path = INTERIM_DIR / "candidate_sites_constraints_chefchaouen.csv"
        if constraints_path.exists():
            cons = pd.read_csv(constraints_path, dtype={"site_id": str})
            cons["site_id"] = cons["site_id"].astype(str)
            sites["site_id"] = sites["site_id"].astype(str)
            # Drop any pre-existing flags so the merge cannot create _x/_y
            # columns, then apply the same policy as the pipeline.
            sites = sites.drop(columns=[c for c in FLAG_COLUMNS if c in sites.columns])
            sites = sites.merge(
                cons[["site_id", *FLAG_COLUMNS]], on="site_id", how="left"
            )
            try:
                sites = apply_constraint_policy(sites, load_parameters().get("constraints", {}))
            except (KeyError, ValueError) as exc:
                raise HTTPException(
                    status_code=503,
                    detail=f"Stage 05c constraints are incomplete: {exc}",
                ) from exc
        else:
            # No per-site constraints CSV available; m2_suitability_sites.csv
            # already represents sites that passed Stage 05c geo screening, so
            # treat all rows as eligible and assign a canonical constraint_status.
            sites["constraint_status"] = "eligible"
            sites["eligible_for_r2"] = 1

    if "eligible_for_r2" in sites.columns:
        sites = sites[sites["eligible_for_r2"] == 1].copy()
    return sites.reset_index(drop=True)


def run_mclp_solve(
    req: SolveRequest,
    db: Session,
    matrix_path: Optional[Path] = None,
) -> R2PlanDetail:
    """Execute on-demand MCLP optimization using exact Stage 05 matrix (D-017)."""
    target_matrix = matrix_path or (INTERIM_DIR / "chefchaouen_site_douar_times.parquet")
    if not target_matrix.exists():
        raise HTTPException(
            status_code=503,
            detail=(
                f"Stage 05 site x douar travel-time matrix not found at {target_matrix}. "
                "Per D-017, Euclidean substitution is disallowed; run pipelines/05b_site_matrix.py "
                "or use precomputed GET /api/v1/scenarios."
            ),
        )

    params = load_parameters()
    cost_per_site = req.cost_per_site_mad or float(
        params.get("costs_mad", {}).get("health_centre", 4_000_000)
    )
    beta_vuln = float(params.get("isolation", {}).get("beta_vulnerability", 0.5))

    sites = _load_candidate_sites()
    sites["site_id"] = sites["site_id"].astype(str)
    sites["commune_code"] = sites["commune_code"].astype(str)

    # Load demand from r1_villages table in PostGIS
    conf_filter = "AND LOWER(geolocation_confidence) = 'high'" if req.high_confidence_only else ""
    demand_rows = db.execute(
        text(f"""
            SELECT douar_code, commune_code, population, vulnerability_pct,
                   time_health_winter_min, equity_intersection
            FROM r1_villages
            WHERE time_health_winter_min IS NOT NULL {conf_filter}
            ORDER BY douar_code
        """)
    ).fetchall()

    if not demand_rows:
        raise HTTPException(status_code=503, detail="No demand points found in r1_villages table.")

    demand = pd.DataFrame(
        demand_rows,
        columns=[
            "douar_code", "commune_code", "population", "vulnerability_pct",
            "time_health_winter_min", "equity_intersection",
        ],
    )
    demand["douar_code"] = demand["douar_code"].astype(str)
    pop = demand["population"].fillna(0).to_numpy(dtype=float)
    vuln_series = demand["vulnerability_pct"].fillna(demand["vulnerability_pct"].median())
    vuln = vuln_series.to_numpy(dtype=float)
    weights = pop * (1.0 + beta_vuln * vuln)
    existing = demand["time_health_winter_min"].to_numpy(dtype=float)

    equity_flags = demand["equity_intersection"].fillna(0).astype(int).to_numpy(dtype=bool)
    if equity_flags.any():
        equity_mask = equity_flags
        equity_group = "vulnerability_intersection_eari"
    else:
        # Fallback for a database without the EARI equity flags. Be explicit
        # in the label rather than claiming the primary definition was used.
        equity_mask = vuln >= np.quantile(vuln, 0.8)
        equity_group = "vulnerability_quintile_fallback"
    uncovered = existing > req.threshold_min
    weights_thr = weights * uncovered
    equity_idx_thr = np.where(equity_mask & uncovered)[0].tolist()

    # Load Stage 05 matrix
    mat = pd.read_parquet(target_matrix)
    if "time_winter_min" not in mat.columns and "time_min" in mat.columns:
        mat = mat.rename(columns={"time_min": "time_winter_min"})
    mat["douar_code"] = mat["douar_code"].astype(str)
    mat["site_id"] = mat["site_id"].astype(str)
    mat = mat[mat["site_id"].isin(sites["site_id"]) & mat["douar_code"].isin(demand["douar_code"])].copy()

    site_idx_map = {s: i for i, s in enumerate(sites["site_id"])}
    mat["j"] = mat["site_id"].map(site_idx_map)
    mat = mat.dropna(subset=["j"]).copy()
    mat["j"] = mat["j"].astype(int)

    sub = mat[mat["time_winter_min"] <= req.threshold_min]
    cov_map = sub.groupby("douar_code")["j"].apply(list).to_dict()
    coverage_sets = [cov_map.get(d, []) for d in demand["douar_code"]]

    site_groups = sites["commune_code"].tolist()
    costs = [cost_per_site] * len(sites)

    kwargs: dict = {}
    if req.objective == "equity_first":
        kwargs["equity_first"] = True
    elif req.objective == "balanced":
        eq_total = sum(weights_thr[i] for i in equity_idx_thr)
        if eq_total > 0:
            eq_probe = solve_mclp(
                weights_thr.tolist(),
                coverage_sets,
                costs,
                req.budget_mad,
                equity_indices=equity_idx_thr,
                equity_first=True,
                site_groups=site_groups,
                max_per_group=req.max_per_commune,
                time_limit_s=req.time_limit_s,
            )
            kwargs["equity_min_fraction"] = 0.5 * eq_probe.equity_weight / eq_total

    res = solve_mclp(
        weights_thr.tolist(),
        coverage_sets,
        costs,
        req.budget_mad,
        equity_indices=equity_idx_thr,
        site_groups=site_groups,
        max_per_group=req.max_per_commune,
        time_limit_s=req.time_limit_s,
        **kwargs,
    )

    selected_sites = sites.iloc[res.selected].copy()
    site_time = (
        mat[mat["j"].isin(res.selected)]
        .groupby("douar_code")["time_winter_min"]
        .min()
        .reindex(demand["douar_code"])
        .to_numpy(dtype=float)
    )
    after = np.where(np.isfinite(site_time), np.minimum(existing, site_time), existing)
    before_cov = existing <= req.threshold_min
    after_cov = after <= req.threshold_min
    total_pop = float(pop.sum()) if pop.sum() > 0 else 1.0
    cov_before_pct = float(100.0 * pop[before_cov].sum() / total_pop)
    cov_after_pct = float(100.0 * pop[after_cov].sum() / total_pop)
    reached = float(pop[after_cov & (~before_cov)].sum())
    cost_used = len(res.selected) * cost_per_site

    eq_denom = float(pop[equity_mask].sum())
    mv_before = float(100.0 * pop[before_cov & equity_mask].sum() / eq_denom) if eq_denom > 0 else None
    mv_after = float(100.0 * pop[after_cov & equity_mask].sum() / eq_denom) if eq_denom > 0 else None
    mv_newly = int(pop[after_cov & (~before_cov) & equity_mask].sum())

    plan_id = f"custom_{req.objective}_{int(req.budget_mad / 1e6)}M_{req.threshold_min}min"
    display_map = {"efficient": "Efficient", "balanced": "Balanced", "equity_first": "Equity-first"}

    site_features = [
        R2SiteFeature(
            id=str(s.site_id),
            geometry=GeometryPoint(type="Point", coordinates=[float(s.lon), float(s.lat)]),
            properties=R2SiteProperties(
                site_id=str(s.site_id),
                plan_id=plan_id,
                commune_code=str(s.commune_code),
                commune_name_fr=str(s.commune_name_fr) if pd.notna(s.commune_name_fr) else None,
                suitability=float(s.suitability) if pd.notna(s.suitability) else None,
                cost_mad=cost_per_site,
                constraint_status=getattr(s, "constraint_status", None),
                in_protected_area_osm=getattr(s, "in_protected_area_osm", None),
                in_forest_osm=getattr(s, "in_forest_osm", None),
                flood_zone_100yr_jrc=getattr(s, "flood_zone_100yr_jrc", None),
                flood_zone_500yr_jrc=getattr(s, "flood_zone_500yr_jrc", None),
                dist_river_m=getattr(s, "dist_river_m", None),
                province="Chefchaouen",
            ),
        )
        for s in selected_sites.itertuples()
    ]

    return R2PlanDetail(
        plan_id=plan_id,
        objective=req.objective,
        demand_confidence="high" if req.high_confidence_only else "all",
        equity_group=equity_group,
        display_name=f"{display_map[req.objective]} (Custom)",
        budget_mad=req.budget_mad,
        threshold_min=req.threshold_min,
        sites_selected=len(res.selected),
        cost_used_mad=cost_used,
        coverage_before_pct=cov_before_pct,
        coverage_after_pct=cov_after_pct,
        coverage_gain_pp=cov_after_pct - cov_before_pct,
        people_reached=reached,
        cost_per_person_mad=(cost_used / reached) if reached > 0 else None,
        uncovered_pop_before=int(pop[uncovered].sum()),
        uncovered_pop_after=int(pop[~after_cov].sum()),
        most_vulnerable_before_pct=mv_before,
        most_vulnerable_after_pct=mv_after,
        most_vulnerable_newly_covered=mv_newly,
        mean_time_before_min=float(np.average(existing, weights=pop)) if pop.sum() > 0 else None,
        mean_time_after_min=float(np.average(after, weights=pop)) if pop.sum() > 0 else None,
        selected_site_ids=";".join(selected_sites["site_id"].tolist()),
        selected_communes=";".join(selected_sites["commune_name_fr"].dropna().astype(str).tolist()),
        status=res.status,
        province="Chefchaouen",
        sites=site_features,
    )


@router.post("/solve", response_model=R2PlanDetail)
def solve_custom_scenario(
    req: SolveRequest,
    db: Session = Depends(get_db),
) -> R2PlanDetail:
    """Solve a custom facility placement scenario on-demand using OR-Tools CP-SAT."""
    return run_mclp_solve(req=req, db=db)
