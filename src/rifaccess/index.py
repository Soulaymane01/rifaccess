"""Effective Access & Resilience Index (EARI).

Shared implementation for R1, R2 and the handoff.

EARI keeps the old R1 access deficit as its base and adds two penalties:

- seasonal penalty: winter − summer health time, normalised by the threshold;
- capacity gap: relative E2SFCA capacity disadvantage.

Vulnerability is an amplifier, not an additive component: a village with zero
access deficit remains at zero even if it is vulnerable. The service bundle
(0–5) and Access Burden (ABI) are companion metrics, not composite components.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

SERVICE_COLS = {
    "road": "time_road_winter_moderate_min",
    "primary_school": "time_primary_school_winter_moderate_min",
    "college": "time_college_winter_moderate_min",
    "health_centre": "time_health_centre_winter_moderate_min",
    "hospital": "time_hospital_winter_moderate_min",
}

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

SCHOOL_TIME_COLUMNS = (
    "time_primary_school_summer_min",
    "time_primary_school_winter_moderate_min",
    "time_primary_school_winter_severe_min",
)


def attach_official_school_access(
    df: pd.DataFrame,
    access: pd.DataFrame,
) -> pd.DataFrame:
    """Replace the Stage 05 school times with the official-school access table.

    The official table carries the same seasonal columns plus the nearest
    school ID/name. Both frames must already have normalized ``douar_code``.
    EARI and ABI depend on primary-school time, so this must run **before**
    ``add_eari`` / ``add_access_burden``.
    """
    out = df.drop(columns=[c for c in SCHOOL_TIME_COLUMNS if c in df.columns], errors="ignore")
    return out.merge(access, on="douar_code", how="left", validate="one_to_one")


def add_eari(df: pd.DataFrame, params: dict) -> pd.DataFrame:
    """Return a copy of *df* with EARI components, score and equity flags.

    EARI is only defined where every service time is observed. Unlocated
    douars keep ``NaN`` (or nullable ``Int64``/``boolean``) in every EARI field;
    they are never filled with a synthetic zero or a median.
    """
    out = df.copy()
    thresholds = params["thresholds_min"]
    weights = params["isolation"]["weights"]
    beta = float(params["isolation"]["beta_vulnerability"])

    located = out[list(SERVICE_COLS.values())].notna().all(axis=1)

    deficit = pd.Series(np.nan, index=out.index, dtype=float)
    if located.any():
        values = np.zeros(int(located.sum()), dtype=float)
        for service, col in SERVICE_COLS.items():
            values += float(weights[service]) * np.clip(
                (out.loc[located, col].to_numpy(dtype=float) - float(thresholds[service]))
                / float(thresholds[service]),
                0.0,
                1.0,
            )
        deficit.loc[located] = values
    out["access_deficit"] = deficit

    bundle = pd.Series(pd.NA, index=out.index, dtype="Int64")
    if located.any():
        bundle.loc[located] = sum(
            (out.loc[located, col] <= float(thresholds[service])).astype(int)
            for service, col in SERVICE_COLS.items()
        )
    out["service_bundle"] = bundle

    gap = (
        out["time_health_centre_winter_moderate_min"]
        - out["time_health_centre_summer_min"]
    ).clip(lower=0.0)
    out["seasonal_gap_min"] = gap.where(located)
    out["seasonal_penalty"] = (
        np.clip(gap / float(thresholds["health_centre"]), 0.0, 1.0).where(located)
    )

    e2sfca = out["e2sfca_health_winter_moderate"].astype(float)
    capacity_gap = 1.0 - e2sfca.rank(pct=True)
    out["capacity_gap"] = capacity_gap.where(located)

    # Vulnerability is a real HCP indicator. For located douars only, a missing
    # value is imputed from the commune median, then the province median; the
    # imputation is flagged so downstream users can exclude it.
    need = out["vulnerability_pct"].astype(float)
    commune_median = out.groupby("commune_code")["vulnerability_pct"].transform("median")
    province_median = out["vulnerability_pct"].median()
    out["need_imputed"] = located & need.isna()
    need = need.fillna(commune_median).fillna(province_median).where(located)
    out["need"] = need

    access_core = (
        EARI_WEIGHTS["access_deficit"] * out["access_deficit"]
        + EARI_WEIGHTS["seasonal_penalty"] * out["seasonal_penalty"]
        + EARI_WEIGHTS["capacity_gap"] * out["capacity_gap"]
    ).clip(0.0, 1.0)
    out["access_core"] = access_core.where(located)
    out["eari"] = (
        100.0 * out["access_core"] * (1.0 + beta * out["need"]) / (1.0 + beta)
    )
    out["eari_rank"] = (
        out["eari"].rank(ascending=False, method="min").astype("Int64")
    )

    out["vuln_q5"] = (
        (out["need"] >= out["need"].quantile(0.8)).astype("boolean").where(located)
    )
    out["eari_top20"] = (
        (out["eari"] >= out["eari"].quantile(0.8)).astype("boolean").where(located)
    )
    out["equity_intersection"] = out["vuln_q5"] & out["eari_top20"]
    return out


def child_population(df: pd.DataFrame) -> pd.Series:
    """Under-15 population, imputed from commune then province medians."""
    share = df["share_under_15"] / 100.0
    commune_median = df.groupby("commune_code")["share_under_15"].transform("median") / 100.0
    province_median = df["share_under_15"].median() / 100.0
    share = share.fillna(commune_median).fillna(province_median)
    return df["population"].fillna(0.0) * share


def add_access_burden(
    df: pd.DataFrame,
    params: dict,
    primary_children: pd.Series | None = None,
) -> pd.DataFrame:
    """Add school/health Access Burden (person-hours per year) [ASSUMPTION].

    ``primary_children`` should be the HCP 7–12 population when available.
    College trips keep the under-15 proxy because HCP does not publish a
    douar-level 12–17 count. The column ``children`` remains the under-15
    population for backward compatibility; ``primary_age_population`` is added
    when supplied.
    """
    out = df.copy()
    thresholds = params["thresholds_min"]
    out["children"] = child_population(out)
    if primary_children is None:
        primary = out["children"]
    else:
        primary = pd.Series(primary_children, index=out.index, dtype=float)
        primary = primary.fillna(out["children"])
        out["primary_age_population"] = primary

    components = {}
    for service, frequency in TRIP_FREQUENCY.items():
        extra_hours = (
            out[SERVICE_COLS[service]] - float(thresholds[service])
        ).clip(lower=0.0) / 60.0
        if service == "primary_school":
            affected = primary
        elif service == "college":
            affected = out["children"]
        else:
            affected = out["population"]
        components[service] = frequency * affected.fillna(0.0) * extra_hours

    located = out[list(SERVICE_COLS.values())].notna().all(axis=1)
    out["abi_primary_school"] = components["primary_school"].where(located)
    out["abi_college"] = components["college"].where(located)
    out["abi_school"] = (components["primary_school"] + components["college"]).where(located)
    out["abi_health"] = (components["health_centre"] + components["hospital"]).where(located)
    out["abi_total"] = out["abi_school"] + out["abi_health"]
    out["abi_per_capita"] = out["abi_total"] / out["population"].replace(0, np.nan)
    return out


def add_school_eari(
    df: pd.DataFrame,
    params: dict,
    need_share: pd.Series | None = None,
) -> pd.DataFrame:
    """School-specific EARI using the official primary-school access table.

    Capacity is intentionally omitted: the MENPS file has no classrooms,
    teachers or students. The index is access + seasonality, amplified by
    primary-school-age need. ``need_share`` should be the HCP 7–12 share of
    population when available; otherwise the under-15 share is used.
    """
    out = df.copy()
    threshold = float(params["thresholds_min"]["primary_school"])
    beta = float(params["isolation"]["beta_vulnerability"])

    located = (
        out["time_primary_school_winter_moderate_min"].notna()
        & out["time_primary_school_summer_min"].notna()
    )

    deficit = np.clip(
        (out["time_primary_school_winter_moderate_min"] - threshold) / threshold,
        0.0,
        1.0,
    ).where(located)
    out["school_access_deficit"] = deficit
    out["school_seasonal_penalty"] = np.clip(
        (
            out["time_primary_school_winter_moderate_min"]
            - out["time_primary_school_summer_min"]
        )
        / threshold,
        0.0,
        1.0,
    ).where(located)

    if need_share is None:
        share = out["share_under_15"] / 100.0
        commune_median = out.groupby("commune_code")["share_under_15"].transform("median") / 100.0
        province_median = out["share_under_15"].median() / 100.0
        share = share.fillna(commune_median).fillna(province_median)
    else:
        share = pd.Series(need_share, index=out.index, dtype=float)
        share = share.fillna(share.median())
    out["school_need"] = share.where(located).rank(pct=True)
    out["school_need_imputed"] = located & pd.Series(need_share, index=out.index, dtype=float).isna() if need_share is not None else located & out["share_under_15"].isna()

    out["school_access_core"] = (
        out["school_access_deficit"] + 0.20 * out["school_seasonal_penalty"]
    ).clip(0.0, 1.0).where(located)
    out["school_eari"] = (
        100.0 * out["school_access_core"] * (1.0 + beta * out["school_need"]) / (1.0 + beta)
    )
    out["school_eari_rank"] = (
        out["school_eari"].rank(ascending=False, method="min").astype("Int64")
    )
    out["school_need_q5"] = (
        (out["school_need"] >= out["school_need"].quantile(0.8)).astype("boolean").where(located)
    )
    out["school_eari_top20"] = (
        (out["school_eari"] >= out["school_eari"].quantile(0.8)).astype("boolean").where(located)
    )
    out["school_equity_intersection"] = out["school_need_q5"] & out["school_eari_top20"]
    return out
