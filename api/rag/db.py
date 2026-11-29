"""Read-only PostGIS access for the RAG backend.

The LLM never writes SQL. Every query in `tools.py` is a fixed, parameterized
statement; this module only provides a safe read-only connection and helpers.
"""

from __future__ import annotations

import os
from typing import Any

import sqlalchemy as sa
from sqlalchemy.exc import SQLAlchemyError

from api.rag.config import DB_URL, READ_ONLY_OPTIONS


def _make_engine():
    kwargs: dict[str, Any] = {
        "pool_pre_ping": True,
        "pool_size": 4,
        "max_overflow": 4,
        "pool_recycle": 1800,
    }
    if str(DB_URL).startswith("postgresql"):
        kwargs["connect_args"] = READ_ONLY_OPTIONS
    return sa.create_engine(DB_URL, **kwargs)


ENGINE = _make_engine()


class DatabaseUnavailable(RuntimeError):
    pass


def fetch_all(sql: str, params: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """Run a fixed, parameterized read-only query and return dictionaries."""
    try:
        with ENGINE.connect() as conn:
            result = conn.execute(sa.text(sql), params or {})
            return [dict(row) for row in result.mappings().all()]
    except SQLAlchemyError as exc:
        raise DatabaseUnavailable(str(exc)) from exc


def fetch_one(sql: str, params: dict[str, Any] | None = None) -> dict[str, Any] | None:
    rows = fetch_all(sql, params)
    return rows[0] if rows else None


def health() -> dict[str, Any]:
    try:
        with ENGINE.connect() as conn:
            version = conn.execute(sa.text("select postgis_version()")).scalar()
            counts = {}
            for table in (
                "r1_villages",
                "r1_communes",
                "douars_geolocated",
                "facilities_tth",
                "r2_plans",
                "r2_sites",
                "school_plans",
                "school_sites",
            ):
                try:
                    counts[table] = int(conn.execute(sa.text(f"select count(*) from {table}")).scalar())
                except SQLAlchemyError:
                    counts[table] = -1
        return {"status": "ok", "postgis_version": version, "tables": counts}
    except Exception as exc:  # noqa: BLE001
        return {"status": "degraded", "error": str(exc)}


def database_name() -> str:
    """Return host/database without credentials, for health output."""
    try:
        return DB_URL.split("@", 1)[-1]
    except Exception:  # noqa: BLE001
        return "unknown"


# Keep the read-only intent explicit in the process environment for operators.
os.environ.setdefault("RIFACCESS_RAG_READ_ONLY", "1")
