"""HCP primary-school-age demography helpers.

HCP publishes the **7–12 population** by commune in the RGPH 2024 commune
indicators. The census note states that this cohort corresponds to ages 6–11 at
the census reference date. We allocate the commune total to douars in
proportion to each douar's under-15 population, because HCP does not publish a
douar-level 7–12 count.

This replaces the earlier under-15 demand proxy. It is a documented allocation,
not an invented count: every commune total comes directly from HCP.
"""

from __future__ import annotations

import pandas as pd

from .config import RAW_DIR

COMMUNE_INDICATORS = RAW_DIR / "hcp" / "rgph2024_commune_indicators.xlsx"
SHEET = "Population"


def load_primary_age_by_commune(commune_codes: set[str] | None = None) -> pd.DataFrame:
    """Load HCP 7–12 population and 6–11 enrollment rate by commune.

    Returns ``commune_code``, ``pop_7_12`` and ``enrollment_6_11_pct``.
    The HCP sheet has three title rows; data starts on row 3 (0-based).
    """
    raw = pd.read_excel(COMMUNE_INDICATORS, sheet_name=SHEET, header=None)
    table = raw.iloc[3:, [0, 1, 31, 32]].copy()
    table.columns = ["commune_code", "commune_name", "pop_7_12", "enrollment_6_11_pct"]
    table["commune_code"] = table["commune_code"].astype(str).str.strip()
    table["commune_name"] = table["commune_name"].astype(str).str.strip()
    table["pop_7_12"] = pd.to_numeric(table["pop_7_12"], errors="coerce")
    table["enrollment_6_11_pct"] = pd.to_numeric(
        table["enrollment_6_11_pct"], errors="coerce"
    )
    table = table[table["pop_7_12"].notna()].copy()

    if commune_codes is not None:
        table = table[table["commune_code"].isin({str(c).strip() for c in commune_codes})]

    if table["commune_code"].duplicated().any():
        dupes = table.loc[table["commune_code"].duplicated(), "commune_code"].tolist()
        raise ValueError(f"Duplicate HCP commune rows for: {dupes}")

    return table.reset_index(drop=True)


def allocate_primary_age(demand: pd.DataFrame, primary: pd.DataFrame) -> pd.DataFrame:
    """Allocate commune 7–12 population to douars by under-15 population share.

    ``demand`` must have ``douar_code``, ``commune_code``, ``population`` and
    ``share_under_15``. Missing under-15 shares are imputed from the commune
    median, then the province median. The resulting commune sums match HCP.
    """
    out = demand.copy()
    out["commune_code"] = out["commune_code"].astype(str)
    primary = primary.copy()
    primary["commune_code"] = primary["commune_code"].astype(str)

    under15 = out["population"].fillna(0.0) * (
        out["share_under_15"] / 100.0
    )
    commune_median = out.groupby("commune_code")["share_under_15"].transform("median") / 100.0
    province_median = out["share_under_15"].median() / 100.0
    imputed_share = (out["share_under_15"] / 100.0).fillna(commune_median).fillna(province_median)
    under15 = out["population"].fillna(0.0) * imputed_share

    out["_under15_weight"] = under15
    totals = out.groupby("commune_code")["_under15_weight"].transform("sum")
    out["_under15_share_within_commune"] = (
        out["_under15_weight"] / totals.replace(0, pd.NA)
    ).fillna(0.0)

    out = out.merge(
        primary[["commune_code", "pop_7_12", "enrollment_6_11_pct"]],
        on="commune_code",
        how="left",
        validate="many_to_one",
    )
    missing = sorted(out.loc[out["pop_7_12"].isna(), "commune_code"].unique())
    if missing:
        raise ValueError(f"No HCP 7-12 population for communes: {missing}")

    out["primary_age_population"] = (
        out["pop_7_12"] * out["_under15_share_within_commune"]
    )
    out["primary_enrollment_pct"] = out["enrollment_6_11_pct"]
    out["primary_age_share"] = (
        out["primary_age_population"] / out["population"].replace(0, pd.NA)
    )
    return out.drop(columns=[
        "_under15_weight",
        "_under15_share_within_commune",
        "pop_7_12",
        "enrollment_6_11_pct",
    ])
