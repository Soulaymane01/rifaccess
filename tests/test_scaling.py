from rifaccess.scaling import TTH_PROVINCES, province_slug, scoped_name


def test_province_slugs_match_geo_pipeline():
    assert province_slug("M'diq-Fnideq") == "mdiq-fnideq"
    assert province_slug("Tétouan") == "tétouan"
    assert province_slug("Tanger-Assilah") == "tanger-assilah"
    assert province_slug("Al Hoceima") == "al_hoceima"
    assert len(TTH_PROVINCES) == 8


def test_chefchaouen_keeps_legacy_names():
    assert scoped_name("features", "chefchaouen") == "features"
    assert scoped_name("m1_cv_metrics", "chefchaouen") == "m1_cv_metrics"


def test_new_provinces_are_scoped():
    assert scoped_name("m2_suitability_sites", "tanger-assilah") == "m2_suitability_sites_tanger-assilah"
    assert scoped_name("desk_validation", "mdiq-fnideq") == "desk_validation_mdiq-fnideq"
