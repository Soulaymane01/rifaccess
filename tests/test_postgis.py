"""Tests for PostGIS database connection, table schemas, and spatial queries."""

from __future__ import annotations

import pytest

pytest.importorskip("sqlalchemy")

from sqlalchemy import create_engine, text  # noqa: E402

from rifaccess.config import db_url  # noqa: E402


@pytest.fixture(scope="module")
def db_engine():
    """Create a database engine and check connectivity."""
    url = db_url()
    try:
        engine = create_engine(url)
        with engine.connect() as conn:
            conn.execute(text("SELECT 1;"))
        return engine
    except Exception as exc:
        pytest.skip(f"PostGIS database not available at {url}: {exc}")


def test_postgis_extension_enabled(db_engine):
    """PostGIS extension is enabled and returns a valid version."""
    with db_engine.connect() as conn:
        ver = conn.execute(text("SELECT PostGIS_Version();")).scalar()
        assert ver is not None
        assert "3." in ver


def test_tth_communes_table(db_engine):
    """tth_communes table exists, has 146 communes, and valid spatial geometry."""
    with db_engine.connect() as conn:
        count = conn.execute(text("SELECT COUNT(*) FROM tth_communes;")).scalar()
        assert count == 146

        # Check geometry CRS is 4326
        srid = conn.execute(
            text("SELECT DISTINCT ST_SRID(geometry) FROM tth_communes;")
        ).fetchall()
        assert len(srid) == 1
        assert srid[0][0] == 4326

        # Check Chefchaouen communes count (28)
        che_count = conn.execute(
            text("SELECT COUNT(*) FROM tth_communes WHERE province = 'Chefchaouen';")
        ).scalar()
        assert che_count == 28


def test_facilities_table(db_engine):
    """facilities_tth table exists and contains fused health/education facilities."""
    with db_engine.connect() as conn:
        count = conn.execute(text("SELECT COUNT(*) FROM facilities_tth;")).scalar()
        assert count > 1000

        # Verify facility types in controlled vocabulary
        types = set(
            r[0] for r in conn.execute(text("SELECT DISTINCT type FROM facilities_tth;")).fetchall()
        )
        assert {"health_centre", "hospital", "primary_school", "college"}.issubset(types)


def test_douars_geolocated_table(db_engine):
    """douars_geolocated table has 3,017 douars with valid confidence tiers."""
    with db_engine.connect() as conn:
        count = conn.execute(text("SELECT COUNT(*) FROM douars_geolocated;")).scalar()
        assert count == 3017

        # Check confidence distribution
        conf_counts = dict(
            conn.execute(
                text("SELECT confidence, COUNT(*) FROM douars_geolocated GROUP BY confidence;")
            ).fetchall()
        )
        assert "high" in conf_counts and conf_counts["high"] > 1000
        assert "medium" in conf_counts
        assert "unlocated" in conf_counts and conf_counts["unlocated"] == 1078
        null_geom_count = conn.execute(
            text("SELECT COUNT(*) FROM douars_geolocated WHERE geometry IS NULL;")
        ).scalar()
        assert null_geom_count == conf_counts["unlocated"]


def test_r1_m1_table(db_engine):
    """r1_m1 keeps 792 pilot predictions and r1_m1_tth covers all 3,017 TTH douars."""
    with db_engine.connect() as conn:
        count = conn.execute(text("SELECT COUNT(*) FROM r1_m1;")).scalar()
        assert count == 792

        tth_count = conn.execute(text("SELECT COUNT(*) FROM r1_m1_tth;")).scalar()
        assert tth_count == 3017

        villages_count = conn.execute(text("SELECT COUNT(*) FROM r1_villages;")).scalar()
        assert villages_count == 3017

        communes_count = conn.execute(text("SELECT COUNT(*) FROM r1_communes;")).scalar()
        assert communes_count == 129

        # Verify no NaN or negative prediction values
        stats = conn.execute(
            text(
                "SELECT MIN(m1_pred_cv), MAX(m1_pred_cv), AVG(m1_pred_cv) "
                "FROM r1_m1;"
            )
        ).fetchone()
        assert stats[0] is not None and stats[0] > 0
        assert stats[1] is not None and stats[1] < 500


def test_spatial_query_point_in_commune(db_engine):
    """Spatial join between douar points and commune polygons works in PostGIS."""
    with db_engine.connect() as conn:
        # Check that douars inside Chefchaouen polygon match province filter
        result = conn.execute(
            text(
                """
                SELECT COUNT(*)
                FROM douars_geolocated d
                JOIN tth_communes c
                  ON ST_Within(d.geometry, c.geometry)
                WHERE c.province = 'Chefchaouen';
                """
            )
        ).scalar()
        # Located douars fall strictly inside the commune boundary
        assert result > 500


def test_school_tables(db_engine):
    """School and R2 health scenario tables cover all 8 TTH provinces (27 plans each)."""
    with db_engine.connect() as conn:
        plans = conn.execute(text("SELECT COUNT(*) FROM school_plans;")).scalar()
        sites = conn.execute(text("SELECT COUNT(*) FROM school_sites;")).scalar()
        assert plans == 216
        assert sites == 376

        pilot_plans = conn.execute(
            text("SELECT COUNT(*) FROM school_plans WHERE province = 'Chefchaouen';")
        ).scalar()
        pilot_sites = conn.execute(
            text("SELECT COUNT(*) FROM school_sites WHERE province = 'Chefchaouen';")
        ).scalar()
        assert pilot_plans == 27
        assert pilot_sites == 54

        r2_plans = conn.execute(text("SELECT COUNT(*) FROM r2_plans;")).scalar()
        r2_sites = conn.execute(text("SELECT COUNT(*) FROM r2_sites;")).scalar()
        assert r2_plans == 216
        assert r2_sites == 189


def test_handoff_schema_1_4_columns(db_engine):
    """The PostGIS tables expose the 1.6.0 EARI, regional rank, and constraint fields."""
    with db_engine.connect() as conn:
        village_cols = {
            r[0]
            for r in conn.execute(
                text(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_name = 'r1_villages';"
                )
            ).fetchall()
        }
        assert {
            "school_eari",
            "school_equity_intersection",
            "share_under_15",
            "primary_age_population",
            "regional_isolation_rank",
            "regional_eari_rank",
            "regional_school_eari_rank",
        } <= village_cols

        commune_cols = {
            r[0]
            for r in conn.execute(
                text(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_name = 'r1_communes';"
                )
            ).fetchall()
        }
        assert {
            "province",
            "regional_priority_rank",
            "mean_eari",
            "mean_school_eari",
            "school_equity_intersection_douars",
            "primary_age_population",
        } <= commune_cols

        site_cols = {
            r[0]
            for r in conn.execute(
                text(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_name = 'r2_sites';"
                )
            ).fetchall()
        }
        assert {"constraint_status", "flood_zone_100yr_jrc", "dist_river_m"} <= site_cols

        # Selected health and school sites must pass the hard constraints.
        bad_health = conn.execute(
            text(
                "SELECT COUNT(*) FROM r2_sites "
                "WHERE in_protected_area_osm = 1 OR flood_zone_100yr_jrc = 1;"
            )
        ).scalar()
        bad_school = conn.execute(
            text(
                "SELECT COUNT(*) FROM school_sites "
                "WHERE in_protected_area_osm = 1 OR flood_zone_100yr_jrc = 1;"
            )
        ).scalar()
        assert bad_health == 0
        assert bad_school == 0
