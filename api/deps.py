"""Database and configuration dependencies for FastAPI."""

from __future__ import annotations

import re
import unicodedata
from typing import Generator, Optional
from fastapi import HTTPException
from fastapi.params import Param
import sqlalchemy as sa
from sqlalchemy.orm import Session, sessionmaker

from rifaccess.config import db_url
from rifaccess.scaling import TTH_PROVINCES, province_slug

# Create engine with connection pooling and health check ping
engine = sa.create_engine(
    db_url(),
    pool_pre_ping=True,
    pool_size=10,
    max_overflow=20,
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def get_db() -> Generator[Session, None, None]:
    """Yield a database session and safely close it afterwards."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def _fold(text: str) -> str:
    nfkd = unicodedata.normalize("NFKD", text.strip().lower())
    folded = "".join(ch for ch in nfkd if not unicodedata.combining(ch))
    folded = re.sub(r"\bm['’\s]+diq\b", "mdiq", folded)
    return re.sub(r"[\s_\-']+", " ", folded).strip()


def _unwrap_str(value: Optional[str]) -> Optional[str]:
    if isinstance(value, Param):
        value = value.default
    return value if isinstance(value, str) else None


def canonical_province_or_raw(province: Optional[str]) -> Optional[str]:
    """Map any TTH province name/slug/accent variant to its canonical name, else raw stripped string."""
    raw = (_unwrap_str(province) or "").strip()
    if not raw:
        return None
    target = _fold(raw)
    for canonical in TTH_PROVINCES:
        if target in {_fold(canonical), _fold(province_slug(canonical))}:
            return canonical
    return raw


def resolve_tth_province(
    province: Optional[str], default: Optional[str] = None
) -> Optional[str]:
    """Normalize a TTH province name or slug to its canonical display name, raising 422 if invalid."""
    raw = (_unwrap_str(province) or "").strip()
    if not raw:
        return default
    resolved = canonical_province_or_raw(raw)
    if resolved in TTH_PROVINCES:
        return resolved
    raise HTTPException(
        status_code=422,
        detail=f"Unknown province {province!r}. Expected one of: {', '.join(TTH_PROVINCES)}.",
    )


def table_has_column(db: Session, table_name: str, column_name: str) -> bool:
    """Return True if the bound database table exposes ``column_name`` without geometry reflection warnings."""
    try:
        bind = db.get_bind()
        if bind is None:
            return False
        dialect = bind.dialect.name
        if dialect == "sqlite":
            rows = db.execute(sa.text(f"PRAGMA table_info({table_name})")).fetchall()
            return any(r[1] == column_name for r in rows)
        found = db.execute(
            sa.text(
                "SELECT 1 FROM information_schema.columns "
                "WHERE table_schema = 'public' AND table_name = :tbl AND column_name = :col LIMIT 1"
            ),
            {"tbl": table_name, "col": column_name},
        ).scalar()
        return bool(found)
    except Exception:
        return False


def build_plan_lookup(
    plan_id: str,
    province: Optional[str],
    *,
    has_base_plan_id: bool = True,
) -> tuple[str, dict[str, str]]:
    """Build SQL WHERE clause & bind params for plan lookup by plan_id or (province, base_plan_id)."""
    clean_id = plan_id.strip()
    params: dict[str, str] = {"plan_id": clean_id}
    clean_prov = _unwrap_str(province)
    if not clean_prov:
        return "p.plan_id = :plan_id", params
    canonical = resolve_tth_province(clean_prov)
    params["province"] = canonical  # type: ignore[assignment]
    if has_base_plan_id:
        return (
            "LOWER(p.province) = LOWER(:province) AND (p.plan_id = :plan_id OR p.base_plan_id = :plan_id)",
            params,
        )
    return "LOWER(p.province) = LOWER(:province) AND p.plan_id = :plan_id", params
