"""Reproducible engineering comparisons used by the notebooks and docs.

The production pipelines remain in ``pipelines/``. This module only compares
model families and decision algorithms on the real pilot data.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Iterable

import lightgbm as lgb
import numpy as np
import pandas as pd
from scipy.stats import spearmanr
from sklearn.base import clone
from sklearn.ensemble import (
    HistGradientBoostingClassifier,
    HistGradientBoostingRegressor,
    RandomForestClassifier,
    RandomForestRegressor,
)
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression, Ridge
from sklearn.metrics import (
    average_precision_score,
    brier_score_loss,
    mean_absolute_error,
    mean_squared_error,
    median_absolute_error,
    r2_score,
    roc_auc_score,
)
from sklearn.model_selection import GroupKFold, StratifiedGroupKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from .codes import normalize_douar_code
from .config import INTERIM_DIR, load_parameters
from .scaling import province_slug
from .index import add_eari, attach_official_school_access
from .optimize import solve_mclp

RANDOM_STATE = 42

M1_FEATURES = [
    "elevation_m", "slope_rise_run", "slope_pct",
    "cost_summer_spm", "cost_winter_mod_spm", "cost_winter_sev_spm",
    "walk_speed_summer_kmh",
    "population", "households", "share_under_15", "share_60_plus",
    "pop_15_plus", "vulnerability_pct", "hcp_missing",
    "dist_paved_road_km", "dist_carrossable_road_km",
    "dist_osm_paved_km", "dist_osm_carrossable_km",
    "population_5km", "population_10km", "population_15km",
    "dist_commune_centroid_km", "commune_population",
    "commune_area_km2", "commune_douar_count",
    "confidence_score", "conf_high", "conf_medium",
    "geo_osm_exact_ar", "geo_osm_fraction_ar",
    "geo_osm_fuzzy_ar", "geo_osm_substring_ar",
]

M2_FEATURES = [
    "elevation_m", "slope_pct", "dist_road_m", "dist_paved_road_m",
    "pop_5km", "pop_10km", "pop_15km", "dist_nearest_douar_km",
    "dist_commune_centroid_km",
]


@dataclass
class DecisionData:
    sites: pd.DataFrame
    demand: pd.DataFrame
    times: np.ndarray  # sites x demand, minutes
    pop: np.ndarray
    weights: np.ndarray
    equity: np.ndarray
    existing: np.ndarray
    threshold: int
    budget: float
    cost_per_site: float

    @property
    def coverage_sets(self) -> list[list[int]]:
        within = self.times <= self.threshold
        return [np.flatnonzero(within[:, i]).tolist() for i in range(self.times.shape[1])]

    @property
    def weights_threshold(self) -> np.ndarray:
        return self.weights * (self.existing > self.threshold)

    @property
    def equity_indices(self) -> list[int]:
        return np.flatnonzero(self.equity & (self.existing > self.threshold)).tolist()


def _regression_metrics(y: np.ndarray, pred: np.ndarray) -> dict:
    rank = float("nan")
    if np.std(pred) > 0 and np.std(y) > 0:
        rank = float(spearmanr(y, pred).statistic)
    return {
        "MAE": float(mean_absolute_error(y, pred)),
        "RMSE": float(np.sqrt(mean_squared_error(y, pred))),
        "MedAE": float(median_absolute_error(y, pred)),
        "R2": float(r2_score(y, pred)),
        "Spearman": rank,
        "Bias": float(np.mean(pred - y)),
    }


def compare_m1_models(
    df: pd.DataFrame,
    features: Iterable[str] = M1_FEATURES,
    target: str = "time_health_centre_winter_moderate_min",
    group_col: str = "commune_code",
) -> pd.DataFrame:
    """Compare regression models with spatial GroupKFold by commune."""
    features = list(features)
    data = df[df[target].notna()].reset_index(drop=True)
    X = data[features]
    y = data[target].to_numpy()
    groups = data[group_col].astype(str).to_numpy()
    n_groups = int(data[group_col].nunique())
    if n_groups < 2:
        raise ValueError(f"Need at least 2 commune groups for spatial CV, got {n_groups}")
    n_splits = min(5, n_groups)
    folds = list(GroupKFold(n_splits=n_splits).split(X, y, groups))

    models = {
        "Median baseline": None,
        "Ridge": make_pipeline(
            SimpleImputer(strategy="median"),
            StandardScaler(),
            Ridge(alpha=1.0),
        ),
        "Random forest": make_pipeline(
            SimpleImputer(strategy="median"),
            RandomForestRegressor(
                n_estimators=300, min_samples_leaf=3,
                random_state=RANDOM_STATE, n_jobs=1,
            ),
        ),
        "HistGradientBoosting": make_pipeline(
            SimpleImputer(strategy="median"),
            HistGradientBoostingRegressor(
                max_iter=300, learning_rate=0.05, max_leaf_nodes=15,
                min_samples_leaf=10, random_state=RANDOM_STATE,
            ),
        ),
        "LightGBM": lgb.LGBMRegressor(
            n_estimators=500, learning_rate=0.04, num_leaves=31,
            min_child_samples=20, subsample=0.8, colsample_bytree=0.8,
            reg_lambda=1.0, objective="regression_l1",
            random_state=RANDOM_STATE, n_jobs=1, verbose=-1,
        ),
    }

    rows = []
    for name, model in models.items():
        t0 = time.time()
        pred = np.full(len(data), np.nan)
        fold_metrics = []
        for train_idx, test_idx in folds:
            if model is None:
                pred[test_idx] = float(np.median(y[train_idx]))
            else:
                fitted = clone(model)
                fitted.fit(X.iloc[train_idx], y[train_idx])
                pred[test_idx] = fitted.predict(X.iloc[test_idx])
            fold_metrics.append(_regression_metrics(y[test_idx], pred[test_idx]))
        row = {
            "model": name,
            **_regression_metrics(y, pred),
            "n_splits": n_splits,
            "fit_seconds": time.time() - t0,
        }
        for key in ("MAE", "RMSE", "R2", "Spearman"):
            values = [m[key] for m in fold_metrics]
            row[f"{key}_fold_mean"] = float(np.mean(values))
            row[f"{key}_fold_std"] = float(np.std(values, ddof=1))
        rows.append(row)
    return pd.DataFrame(rows).sort_values("MAE").reset_index(drop=True)


def compare_m2_models(
    train: pd.DataFrame,
    features: Iterable[str] = M2_FEATURES,
    label_col: str = "label",
    group_col: str = "commune_code",
) -> pd.DataFrame:
    """Compare presence classifiers with StratifiedGroupKFold by commune."""
    features = list(features)
    X = train[features]
    y = train[label_col].to_numpy()
    groups = train[group_col].astype(str).to_numpy()
    n_groups = int(train[group_col].nunique())
    n_splits = min(5, n_groups, int((y == 1).sum()), int((y == 0).sum()))
    if n_splits < 2:
        raise ValueError(
            f"Need at least 2 groups and 2 samples per class for spatial CV; "
            f"got groups={n_groups}, positives={int((y == 1).sum())}, negatives={int((y == 0).sum())}"
        )
    folds = list(StratifiedGroupKFold(
        n_splits=n_splits, shuffle=True, random_state=RANDOM_STATE,
    ).split(X, y, groups))

    models = {
        "Prevalence baseline": None,
        "Logistic regression": make_pipeline(
            SimpleImputer(strategy="median"),
            StandardScaler(),
            LogisticRegression(max_iter=2000, class_weight="balanced"),
        ),
        "Random forest": make_pipeline(
            SimpleImputer(strategy="median"),
            RandomForestClassifier(
                n_estimators=400, min_samples_leaf=3,
                class_weight="balanced", random_state=RANDOM_STATE, n_jobs=1,
            ),
        ),
        "HistGradientBoosting": make_pipeline(
            SimpleImputer(strategy="median"),
            HistGradientBoostingClassifier(
                max_iter=300, learning_rate=0.05, max_leaf_nodes=15,
                min_samples_leaf=10, class_weight="balanced",
                random_state=RANDOM_STATE,
            ),
        ),
        "LightGBM": lgb.LGBMClassifier(
            n_estimators=350, learning_rate=0.05, num_leaves=15,
            min_child_samples=10, subsample=0.8, colsample_bytree=0.8,
            class_weight="balanced", random_state=RANDOM_STATE,
            n_jobs=1, verbose=-1,
        ),
    }

    rows = []
    for name, model in models.items():
        t0 = time.time()
        prob = np.full(len(train), np.nan)
        aucs, aps = [], []
        for train_idx, test_idx in folds:
            if model is None:
                prob[test_idx] = float(y[train_idx].mean())
            else:
                fitted = clone(model)
                fitted.fit(X.iloc[train_idx], y[train_idx])
                prob[test_idx] = fitted.predict_proba(X.iloc[test_idx])[:, 1]
            aucs.append(float(roc_auc_score(y[test_idx], prob[test_idx])))
            aps.append(float(average_precision_score(y[test_idx], prob[test_idx])))
        rows.append({
            "model": name,
            "n_splits": n_splits,
            "AUC": float(roc_auc_score(y, prob)),
            "AP": float(average_precision_score(y, prob)),
            "Brier": float(brier_score_loss(y, prob)),
            "accuracy@0.5": float(np.mean((prob >= 0.5) == y)),
            "AUC_fold_mean": float(np.mean(aucs)),
            "AUC_fold_std": float(np.std(aucs, ddof=1)),
            "AP_fold_mean": float(np.mean(aps)),
            "AP_fold_std": float(np.std(aps, ddof=1)),
            "fit_seconds": time.time() - t0,
        })
    return pd.DataFrame(rows).sort_values("AUC", ascending=False).reset_index(drop=True)


def build_decision_data(
    threshold: int = 60,
    budget: float = 8_000_000,
    cost_per_site: float = 4_000_000,
    province: str = "Chefchaouen",
) -> DecisionData:
    """Build the demand/site matrices used by the decision-algorithm comparison."""
    slug = province_slug(province)
    sites = pd.read_parquet(INTERIM_DIR / f"candidate_sites_{slug}_scored.parquet")
    sites = sites[
        (sites["near_existing_health"] == 0) & (sites["eligible_for_r2"] == 1)
    ].reset_index(drop=True)
    sites["site_id"] = sites["site_id"].astype(str)
    sites["commune_code"] = sites["commune_code"].astype(str)

    demand = pd.read_parquet(INTERIM_DIR / f"douars_access_{slug}.parquet")
    demand["douar_code"] = normalize_douar_code(demand["douar_code"])
    demand["commune_code"] = demand["commune_code"].astype(str)
    official = INTERIM_DIR / f"douars_access_{slug}_official_schools.parquet"
    if official.exists():
        access = pd.read_parquet(official)
        access["douar_code"] = normalize_douar_code(access["douar_code"])
        demand = attach_official_school_access(demand, access)
    demand = demand[demand["time_health_centre_winter_moderate_min"].notna()].reset_index(drop=True)
    demand = add_eari(demand, load_parameters())
    demand = demand.sort_values("douar_code").reset_index(drop=True)

    matrix = pd.read_parquet(INTERIM_DIR / f"{slug}_site_douar_times.parquet")
    matrix["site_id"] = matrix["site_id"].astype(str)
    matrix["douar_code"] = normalize_douar_code(matrix["douar_code"])
    matrix = matrix[
        matrix["site_id"].isin(sites["site_id"])
        & matrix["douar_code"].isin(demand["douar_code"])
    ].copy()
    site_pos = {s: i for i, s in enumerate(sites["site_id"])}
    demand_pos = {d: i for i, d in enumerate(demand["douar_code"])}
    if matrix.empty:
        raise RuntimeError("No matrix rows for the selected sites/demand.")
    times = np.full((len(sites), len(demand)), np.inf, dtype=float)
    times[
        matrix["site_id"].map(site_pos).to_numpy(dtype=int),
        matrix["douar_code"].map(demand_pos).to_numpy(dtype=int),
    ] = matrix["time_winter_min"].to_numpy(dtype=float)

    pop = demand["population"].fillna(0).to_numpy(dtype=float)
    if demand["vulnerability_pct"].notna().any():
        vuln = demand["vulnerability_pct"].fillna(demand["vulnerability_pct"].median()).to_numpy(dtype=float)
    else:
        vuln = np.zeros(len(demand), dtype=float)
    return DecisionData(
        sites=sites,
        demand=demand,
        times=times,
        pop=pop,
        weights=pop * (1.0 + 0.5 * vuln),
        equity=demand["equity_intersection"].to_numpy(dtype=bool),
        existing=demand["time_health_centre_winter_moderate_min"].to_numpy(dtype=float),
        threshold=threshold,
        budget=budget,
        cost_per_site=cost_per_site,
    )


def _evaluate(data: DecisionData, selected: list[int], algorithm: str) -> dict:
    if selected:
        selected_times = data.times[selected].min(axis=0)
    else:
        selected_times = np.full(len(data.pop), np.inf)
    after = np.minimum(data.existing, selected_times)
    before_cov = data.existing <= data.threshold
    after_cov = after <= data.threshold
    total = data.pop.sum() or 1.0
    eq_total = data.pop[data.equity].sum()
    reached = float(data.pop[after_cov & ~before_cov].sum())
    equity_new = float(data.pop[data.equity & after_cov & ~before_cov].sum())
    chosen = data.sites.iloc[selected]
    return {
        "algorithm": algorithm,
        "sites": len(selected),
        "selected_site_ids": ";".join(chosen["site_id"].tolist()),
        "selected_communes": ";".join(chosen["commune_name_fr"].tolist()),
        "coverage_before_pct": float(100 * data.pop[before_cov].sum() / total),
        "coverage_after_pct": float(100 * data.pop[after_cov].sum() / total),
        "coverage_gain_pp": float(100 * (data.pop[after_cov].sum() - data.pop[before_cov].sum()) / total),
        "people_reached": reached,
        "equity_before_pct": float(100 * data.pop[data.equity & before_cov].sum() / eq_total) if eq_total else None,
        "equity_after_pct": float(100 * data.pop[data.equity & after_cov].sum() / eq_total) if eq_total else None,
        "equity_newly_covered": equity_new,
        "mean_time_before_min": float(np.average(data.existing, weights=data.pop)),
        "mean_time_after_min": float(np.average(after, weights=data.pop)),
        "cost_mad": len(selected) * data.cost_per_site,
    }


def _greedy_max_coverage(data: DecisionData) -> list[int]:
    k = int(round(data.budget / data.cost_per_site))
    selected: list[int] = []
    used_communes: set[str] = set()
    covered = np.zeros(len(data.pop), dtype=bool)
    for _ in range(k):
        best_j, best_gain = None, -1.0
        for j, row in data.sites.iterrows():
            if row["commune_code"] in used_communes:
                continue
            gain = float(np.sum(
                data.weights_threshold * (~covered) * (data.times[j] <= data.threshold)
            ))
            if gain > best_gain:
                best_j, best_gain = int(j), gain
        if best_j is None:
            break
        selected.append(best_j)
        used_communes.add(data.sites.iloc[best_j]["commune_code"])
        covered |= data.times[best_j] <= data.threshold
    return selected


def _greedy_p_median(data: DecisionData) -> list[int]:
    k = int(round(data.budget / data.cost_per_site))
    selected: list[int] = []
    used_communes: set[str] = set()
    best_time = np.full(len(data.pop), np.inf)
    weighted_pop = data.pop / (data.pop.sum() or 1.0)
    for _ in range(k):
        best_j, best_score = None, np.inf
        for j, row in data.sites.iterrows():
            if row["commune_code"] in used_communes:
                continue
            score = float(np.sum(weighted_pop * np.minimum(best_time, data.times[j])))
            if score < best_score:
                best_j, best_score = int(j), score
        if best_j is None:
            break
        selected.append(best_j)
        used_communes.add(data.sites.iloc[best_j]["commune_code"])
        best_time = np.minimum(best_time, data.times[best_j])
    return selected


def _exact_p_median_two(data: DecisionData) -> list[int]:
    """Exact p-median for k=2 by enumerating commune-distinct pairs."""
    n = len(data.sites)
    weighted_pop = data.pop / (data.pop.sum() or 1.0)
    communes = data.sites["commune_code"].to_numpy()
    best_pair: tuple[int, int] | None = None
    best_score = np.inf
    for i in range(n):
        for j in range(i + 1, n):
            if communes[i] == communes[j]:
                continue
            score = float(np.sum(weighted_pop * np.minimum(data.times[i], data.times[j])))
            if score < best_score:
                best_pair, best_score = (i, j), score
    return list(best_pair) if best_pair else []


def _m2_top_k(data: DecisionData) -> list[int]:
    k = int(round(data.budget / data.cost_per_site))
    selected: list[int] = []
    used: set[str] = set()
    for j in data.sites["suitability"].sort_values(ascending=False).index:
        if data.sites.iloc[j]["commune_code"] in used:
            continue
        selected.append(int(j))
        used.add(data.sites.iloc[j]["commune_code"])
        if len(selected) == k:
            break
    return selected


def compare_decision_algorithms(data: DecisionData | None = None) -> pd.DataFrame:
    """Compare MCLP variants, greedy coverage, greedy p-median and M2 ranking."""
    data = data or build_decision_data()
    coverage_sets = data.coverage_sets
    weights = data.weights_threshold
    equity_idx = data.equity_indices
    groups = data.sites["commune_code"].tolist()
    costs = [data.cost_per_site] * len(data.sites)

    rows: list[dict] = []

    def exact(objective: str, **kwargs):
        return solve_mclp(
            weights.tolist(), coverage_sets, costs, data.budget,
            equity_indices=equity_idx, site_groups=groups, max_per_group=1,
            time_limit_s=30.0, deterministic=True, **kwargs,
        ).selected

    rows.append(_evaluate(data, exact("efficient"), "MCLP efficient"))
    probe = solve_mclp(
        weights.tolist(), coverage_sets, costs, data.budget,
        equity_indices=equity_idx, equity_first=True,
        site_groups=groups, max_per_group=1, time_limit_s=30.0, deterministic=True,
    )
    eq_total = float(weights[equity_idx].sum()) if equity_idx else 0.0
    eq_floor = 0.5 * probe.equity_weight / eq_total if eq_total else 0.0
    rows.append(_evaluate(
        data,
        exact("balanced", equity_min_fraction=eq_floor),
        "MCLP balanced",
    ))
    rows.append(_evaluate(data, exact("equity_first", equity_first=True), "MCLP equity-first"))
    rows.append(_evaluate(
        data,
        solve_mclp(
            weights.tolist(), coverage_sets, costs, data.budget,
            equity_indices=equity_idx, site_groups=None, max_per_group=None,
            time_limit_s=30.0, deterministic=True,
        ).selected,
        "MCLP efficient — no commune cap",
    ))
    if int(round(data.budget / data.cost_per_site)) == 2:
        rows.append(_evaluate(data, _exact_p_median_two(data), "Exact p-median"))
    rows.append(_evaluate(data, _greedy_max_coverage(data), "Greedy max coverage"))
    rows.append(_evaluate(data, _greedy_p_median(data), "Greedy p-median"))
    rows.append(_evaluate(data, _m2_top_k(data), "M2 suitability top-k"))
    out = pd.DataFrame(rows)
    return out
