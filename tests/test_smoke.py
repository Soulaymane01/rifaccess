from rifaccess.config import INTERIM_DIR, MANIFEST, load_parameters


def test_isolation_weights_sum_to_one():
    params = load_parameters()
    weights = params["isolation"]["weights"]
    assert abs(sum(weights.values()) - 1.0) < 1e-9


def test_metric_crs_is_set():
    params = load_parameters()
    assert params["project"]["crs_metric"] == "EPSG:32630"


def test_manifest_exists():
    assert MANIFEST.exists(), "Run: python3 scripts/download_data.py --tier core"


def test_commune_layer_exists():
    layer = INTERIM_DIR / "osm" / "tth_communes.gpkg"
    assert layer.exists(), "Run: .venv/bin/python scripts/prepare_hcp.py"


def test_m1_artifacts_exist():
    from rifaccess.config import MODELS_DIR, OUTPUT_DIR

    assert (MODELS_DIR / "m1_village_access" / "CARD.md").exists()
    assert (OUTPUT_DIR / "tables" / "m1_cv_metrics.csv").exists()


def test_desk_validation_artifacts_exist():
    from rifaccess.config import OUTPUT_DIR

    assert (OUTPUT_DIR / "tables" / "desk_validation_summary.json").exists()
    assert (OUTPUT_DIR / "maps" / "desk_validation.png").exists()


def test_m2_artifacts_exist():
    from rifaccess.config import MODELS_DIR, OUTPUT_DIR

    assert (MODELS_DIR / "m2_site_suitability" / "CARD.md").exists()
    assert (OUTPUT_DIR / "tables" / "m2_suitability_cv.csv").exists()


def test_r2_artifacts_exist():
    import pandas as pd

    from rifaccess.config import OUTPUT_DIR

    plans = OUTPUT_DIR / "tables" / "r2_plans.csv"
    assert plans.exists()
    assert (OUTPUT_DIR / "maps" / "r2_plans.png").exists()
    df = pd.read_csv(plans)
    assert len(df) == 27
    assert (df["demand_confidence"] == "all").all()
    assert (df["equity_group"] == "vulnerability_intersection_eari").all()


def test_sensitivity_artifacts_exist():
    import pandas as pd

    from rifaccess.config import OUTPUT_DIR

    path = OUTPUT_DIR / "tables" / "r2_sensitivity.csv"
    assert path.exists()
    assert (OUTPUT_DIR / "tables" / "r2_sensitivity_summary.csv").exists()
    df = pd.read_csv(path)
    assert "confidence_high" in set(df["scenario"])


def test_handoff_contract():
    import json

    import pandas as pd

    from rifaccess.config import OUTPUT_DIR

    handoff = OUTPUT_DIR / "handoff"
    manifest = json.loads((handoff / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["schema_version"] == "1.6.0"
    assert manifest["province"] == "Chefchaouen"

    villages = pd.read_csv(handoff / "r1_villages.csv", dtype={"douar_code": str})
    assert len(villages) == 792
    assert villages["douar_code"].is_unique
    required = {"douar_code", "geolocation_confidence", "time_health_winter_min",
                "isolation_score_winter", "m1_pred_winter_min", "eari",
                "equity_intersection", "service_bundle", "school_eari",
                "school_equity_intersection", "primary_age_population"}
    assert required <= set(villages.columns)
    assert villages["m1_pred_winter_min"].notna().sum() == 580
    assert villages.loc[villages["geolocation_confidence"] == "unlocated", "m1_pred_winter_min"].isna().all()
    assert villages.loc[villages["geolocation_confidence"] == "unlocated", "eari"].isna().all()

    communes = pd.read_csv(handoff / "r1_communes.csv", dtype={"commune_code": str})
    assert len(communes) == 27
    plans = pd.read_csv(handoff / "r2_plans.csv")
    sites = pd.read_csv(handoff / "r2_sites.csv")
    assert len(plans) == 27
    assert set(sites["plan_id"]).issubset(set(plans["plan_id"]))
    assert (plans["equity_group"] == "vulnerability_intersection_eari").all()

    school_plans = pd.read_csv(handoff / "school_plans.csv")
    school_sites = pd.read_csv(handoff / "school_sites.csv")
    assert len(school_plans) == 27
    assert set(school_sites["plan_id"]).issubset(set(school_plans["plan_id"]))
    assert (school_plans["equity_group"] == "primary_age_intersection_school_eari").all()
    assert "school" in manifest["headline"]
    assert manifest["headline"]["school"]["equity_group_children"] == 1653
    assert manifest["headline"]["r1_school_eari"]["equity_intersection_children"] == 1653
    caveats = " ".join(manifest["caveats"]).lower()
    assert "protected areas" in caveats and "100-year flood" in caveats
    assert "no land tenure, flood" not in caveats


def test_school_siting_artifacts_exist():
    import pandas as pd

    from rifaccess.config import MODELS_DIR, OUTPUT_DIR

    assert (MODELS_DIR / "school_site_suitability" / "CARD.md").exists()
    assert (OUTPUT_DIR / "maps" / "school_siting.png").exists()

    plans = pd.read_csv(OUTPUT_DIR / "tables" / "school_plans.csv")
    sites = pd.read_csv(OUTPUT_DIR / "tables" / "school_sites.csv")
    cv = pd.read_csv(OUTPUT_DIR / "tables" / "school_m2_cv.csv")
    assert len(plans) == 27
    assert (plans["sites_selected"] >= 1).all()
    assert (plans["demand_confidence"] == "all").all()
    assert (plans["equity_group"] == "primary_age_intersection_school_eari").all()
    assert cv.loc[0, "auc"] > 0.9
    assert not sites.groupby("plan_id")["commune_code"].apply(lambda s: s.duplicated().any()).any()


def test_index_spike_artifacts_exist():
    import json

    from rifaccess.config import OUTPUT_DIR

    summary = OUTPUT_DIR / "tables" / "index_spike_summary.json"
    assert summary.exists()
    data = json.loads(summary.read_text(encoding="utf-8"))
    assert data["n_douars"] == 580
    assert data["n_douars_total"] == 792
    assert data["douars_unlocated"] == 212
    assert data["comparison"]["spearman"] > 0.85
    assert (OUTPUT_DIR / "maps" / "index_old.png").exists()
    assert (OUTPUT_DIR / "maps" / "index_eari.png").exists()


def test_school_validation_and_capacity_artifacts_exist():
    import json

    from rifaccess.config import OUTPUT_DIR

    validation = OUTPUT_DIR / "tables" / "school_access_validation_summary.json"
    capacity = OUTPUT_DIR / "tables" / "capacity_pressure_summary.json"
    assert validation.exists()
    assert capacity.exists()

    v = json.loads(validation.read_text(encoding="utf-8"))
    assert v["n"] == 466
    assert -1.0 <= v["spearman_all"] <= 1.0

    c = json.loads(capacity.read_text(encoding="utf-8"))
    assert c["existing_facilities"] > 0
    assert c["selected_site_rows"] == 54
    assert c["selected_overload_sites"] == 0


def test_engineering_evidence_artifacts_exist():
    import json
    from pathlib import Path

    from rifaccess.config import OUTPUT_DIR

    root = Path(__file__).resolve().parents[1]
    tables = OUTPUT_DIR / "tables"
    required = [
        tables / "model_selection_m1.csv",
        tables / "model_selection_m2_health.csv",
        tables / "model_selection_m2_school.csv",
        tables / "decision_algorithms_8m_60.csv",
    ]
    for path in required:
        assert path.exists(), f"run pipelines/18_engineering_evidence.py, missing {path}"
    for name in (
        "00_data_engineering.ipynb",
        "01_m1_model_selection.ipynb",
        "02_m2_model_selection.ipynb",
        "03_decision_algorithms.ipynb",
    ):
        assert (root / "notebooks" / name).exists()

    import pandas as pd

    m1 = pd.read_csv(tables / "model_selection_m1.csv")
    assert {"model", "MAE", "Spearman"} <= set(m1.columns)
    algorithms = pd.read_csv(tables / "decision_algorithms_8m_60.csv")
    assert {"MCLP efficient", "Greedy p-median", "M2 suitability top-k"} <= set(algorithms["algorithm"])
    summary = json.loads((tables / "engineering_evidence_summary.json").read_text(encoding="utf-8"))
    assert summary["m1"]["best_mae"]
