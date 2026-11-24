"""Database and configuration dependencies for FastAPI."""

from __future__ import annotations

from typing import Generator
import sqlalchemy as sa
from sqlalchemy.orm import Session, sessionmaker

from rifaccess.config import db_url, load_parameters, load_sources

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
