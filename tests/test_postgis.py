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
        assert "unlocated" in conf_counts

        null_geom_count = conn.execute(
            text("SELECT COUNT(*) FROM douars_geolocated WHERE geometry IS NULL;")
        ).scalar()
        assert null_geom_count == conf_counts["unlocated"]


def test_r1_m1_table(db_engine):
    """r1_m1 table contains predictions for 792 Chefchaouen douars."""
    with db_engine.connect() as conn:
        count = conn.execute(text("SELECT COUNT(*) FROM r1_m1;")).scalar()
        assert count == 792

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
        # Located Chefchaouen douars fall strictly inside commune boundaries (unlocated have NULL geometry)
        assert result > 500


def test_school_tables(db_engine):
    """School scenario tables are loaded with 27 plans and 54 selected sites."""
    with db_engine.connect() as conn:
        plans = conn.execute(text("SELECT COUNT(*) FROM school_plans;")).scalar()
        sites = conn.execute(text("SELECT COUNT(*) FROM school_sites;")).scalar()
        assert plans == 27
        assert sites == 54


def test_handoff_schema_1_4_columns(db_engine):
    """The PostGIS tables expose the 1.5.0 EARI, primary-age and constraint fields."""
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
        assert {"school_eari", "school_equity_intersection", "share_under_15", "primary_age_population"} <= village_cols

        commune_cols = {
            r[0]
            for r in conn.execute(
                text(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_name = 'r1_communes';"
                )
            ).fetchall()
        }
        assert {"mean_eari", "mean_school_eari", "school_equity_intersection_douars", "primary_age_population"} <= commune_cols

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

        # Selected sites must pass the hard constraints.
        bad = conn.execute(
            text(
                "SELECT COUNT(*) FROM r2_sites "
                "WHERE in_protected_area_osm = 1 OR flood_zone_100yr_jrc = 1;"
            )
        ).scalar()
        assert bad == 0
