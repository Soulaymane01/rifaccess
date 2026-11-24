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
    from rifaccess.config import OUTPUT_DIR

    assert (OUTPUT_DIR / "tables" / "r2_plans.csv").exists()
    assert (OUTPUT_DIR / "maps" / "r2_plans.png").exists()
