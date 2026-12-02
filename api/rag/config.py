"""Configuration for the RifAccess RAG backend."""

from __future__ import annotations

import os
from pathlib import Path

from rifaccess.config import MODELS_DIR, OUTPUT_DIR, ROOT, db_url, load_parameters
from rifaccess.scaling import PILOT_SLUG, TTH_PROVINCES, province_slug, scoped_name

RAG_MODEL = os.getenv("RAG_MODEL", "qwen2.5-coder:7b")
OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434").rstrip("/")
RAG_PORT = int(os.getenv("RAG_PORT", "8001"))
RAG_HOST = os.getenv("RAG_HOST", "0.0.0.0")
DB_URL = os.getenv("RIFACCESS_DB", db_url())
READ_ONLY_OPTIONS = {"options": "-c default_transaction_read_only=on"}
MAX_QUESTION_CHARS = 1000
MAX_CONTEXT_CHARS = 9000
LLM_TIMEOUT_S = float(os.getenv("RAG_LLM_TIMEOUT_S", "120"))
SESSION_TTL_S = int(os.getenv("RAG_SESSION_TTL_S", "7200"))
MAX_SESSIONS = int(os.getenv("RAG_MAX_SESSIONS", "200"))

DEFAULT_CORS_ORIGINS = (
    "http://localhost:3000,http://127.0.0.1:3000,"
    "http://localhost:5173,http://127.0.0.1:5173,"
    "http://localhost:5175,http://127.0.0.1:5175,"
    "http://localhost:8001,http://127.0.0.1:8001,"
    "http://localhost:8002,http://127.0.0.1:8002"
)
CORS_ORIGINS = [
    origin.strip()
    for origin in os.getenv("RIFACCESS_CORS_ORIGINS", DEFAULT_CORS_ORIGINS).split(",")
    if origin.strip()
]

MANIFEST_PATH = OUTPUT_DIR / "handoff" / "manifest.json"
HANDOFF_DIR = OUTPUT_DIR / "handoff"
TABLES_DIR = OUTPUT_DIR / "tables"
MODELS_ROOT = MODELS_DIR
PARAMS = load_parameters()


def handoff_dir(province: str | None = None) -> Path:
    """Return handoff folder for a TTH province (Chefchaouen stays at root output/handoff/)."""
    if not province:
        return HANDOFF_DIR
    slug = province_slug(province)
    return HANDOFF_DIR if slug == PILOT_SLUG else HANDOFF_DIR / slug


def manifest_path(province: str | None = None) -> Path:
    return handoff_dir(province) / "manifest.json"

SERVICE_LABELS = {
    "health": "centre de santé",
    "school": "école primaire",
    "college": "collège",
    "hospital": "hôpital",
    "road": "route goudronnée (à pied)",
}

SERVICE_TIME_COLUMNS = {
    "health": "time_health_winter_min",
    "school": "time_primary_school_winter_min",
    "college": "time_college_winter_min",
    "hospital": "time_hospital_winter_min",
    "road": "time_road_winter_min",
}

SERVICE_THRESHOLDS = {
    "health": 60,
    "school": 30,
    "college": 60,
    "hospital": 120,
    "road": 30,
}

SCENARIO_CONFIG = {
    "health": {
        "plans": "r2_plans",
        "sites": "r2_sites",
        "reached": "people_reached",
        "vulnerable": "most_vulnerable_newly_covered",
        "uncovered_before": "uncovered_pop_before",
        "uncovered_after": "uncovered_pop_after",
        "cost": "cost_per_person_mad",
        "unit": "personnes",
    },
    "school": {
        "plans": "school_plans",
        "sites": "school_sites",
        "reached": "children_reached",
        "vulnerable": "vulnerable_children_newly_covered",
        "uncovered_before": "uncovered_children_before",
        "uncovered_after": "uncovered_children_after",
        "cost": "cost_per_child_mad",
        "unit": "enfants",
    },
}

PLAN_BUDGETS = {
    "health": (4_000_000, 8_000_000, 12_000_000),
    "school": (2_000_000, 4_000_000, 6_000_000),
}
PLAN_THRESHOLDS = {
    "health": (60, 90, 120),
    "school": (15, 30, 45),
}

DATA_POLICY = (
    "Les données brutes HCP et les fichiers data_supp sont internes et non "
    "redistribuables. L'assistant ne doit pas exporter de lignes brutes ni de "
    "fichiers Excel. Il peut utiliser des agrégats communaux et les sorties "
    "du projet (output/handoff, output/tables, model cards)."
)
