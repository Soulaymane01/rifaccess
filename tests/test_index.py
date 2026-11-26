import pandas as pd

from rifaccess.config import load_parameters
from rifaccess.index import add_eari


def _row(**overrides):
    base = {
        "douar_code": "1510303201001",
        "commune_code": "11510303",
        "vulnerability_pct": 0.5,
        "time_road_winter_moderate_min": 30.0,
        "time_primary_school_winter_moderate_min": 30.0,
        "time_college_winter_moderate_min": 60.0,
        "time_health_centre_winter_moderate_min": 60.0,
        "time_hospital_winter_moderate_min": 120.0,
        "time_health_centre_summer_min": 60.0,
        "e2sfca_health_winter_moderate": 1.0,
    }
    base.update(overrides)
    return base


def test_zero_access_deficit_stays_zero():
    params = load_parameters()
    df = pd.DataFrame([
        _row(douar_code="1555555555001", e2sfca_health_winter_moderate=10.0),
        _row(
            douar_code="1555555555002",
            vulnerability_pct=0.9,
            time_health_centre_winter_moderate_min=180.0,
            time_health_centre_summer_min=120.0,
            e2sfca_health_winter_moderate=1.0,
        ),
    ])
    out = add_eari(df, params)
    assert out.loc[0, "access_deficit"] == 0
    assert out.loc[0, "eari"] == 0
    assert out.loc[1, "eari"] > 0
    assert out.loc[1, "seasonal_penalty"] > 0


def test_school_eari_zero_access_stays_zero():
    from rifaccess.index import add_school_eari

    params = load_parameters()
    df = pd.DataFrame([{
        "douar_code": "1510303201001",
        "commune_code": "11510303",
        "share_under_15": 30.0,
        "time_primary_school_winter_moderate_min": 30.0,
        "time_primary_school_summer_min": 30.0,
    }])
    out = add_school_eari(df, params)
    assert out.loc[0, "school_access_deficit"] == 0
    assert out.loc[0, "school_eari"] == 0


def test_attach_official_school_access_replaces_old_times():
    from rifaccess.index import attach_official_school_access

    demand = pd.DataFrame([{
        "douar_code": "1510303201001",
        "time_primary_school_summer_min": 20.0,
        "time_primary_school_winter_moderate_min": 25.0,
        "time_primary_school_winter_severe_min": 30.0,
    }])
    access = pd.DataFrame([{
        "douar_code": "1510303201001",
        "time_primary_school_summer_min": 15.0,
        "time_primary_school_winter_moderate_min": 18.0,
        "time_primary_school_winter_severe_min": 20.0,
        "nearest_primary_school_id": "MENPS-CH-001",
        "nearest_primary_school_name": "Test school",
    }])
    out = attach_official_school_access(demand, access)
    assert out.loc[0, "time_primary_school_winter_moderate_min"] == 18.0
    assert out.loc[0, "nearest_primary_school_id"] == "MENPS-CH-001"
