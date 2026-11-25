"""Main FastAPI application entrypoint."""

from __future__ import annotations

import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse

from api.routers import communes, douars, facilities, meta, scenarios, school_scenarios

app = FastAPI(
    title="RifAccess API",
    description=(
        "Territorial access diagnosis, rural isolation metrics, and infrastructure "
        "decision support API for the Tanger-Tétouan-Al Hoceima region (Morocco)."
    ),
    version="0.3.0",
    docs_url="/docs",
    redoc_url="/redoc",
)

# Enable CORS for the local dashboard. Override in deployment with a
# comma-separated RIFACCESS_CORS_ORIGINS allow-list.
_default_origins = (
    "http://localhost:3000,http://127.0.0.1:3000,"
    "http://localhost:5173,http://127.0.0.1:5173,"
    "http://localhost:5175,http://127.0.0.1:5175"
)
_cors_origins = [
    origin.strip()
    for origin in os.getenv("RIFACCESS_CORS_ORIGINS", _default_origins).split(",")
    if origin.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Mount API routers under /api/v1
app.include_router(meta.router, prefix="/api/v1")
app.include_router(douars.router, prefix="/api/v1")
app.include_router(communes.router, prefix="/api/v1")
app.include_router(facilities.router, prefix="/api/v1")
app.include_router(scenarios.router, prefix="/api/v1")
app.include_router(school_scenarios.router, prefix="/api/v1")

# Also bind /villages and /scenarios at root level for dashboard convenience
app.include_router(douars.router, include_in_schema=False)
app.include_router(scenarios.router, include_in_schema=False)
app.include_router(school_scenarios.router, include_in_schema=False)


@app.get("/", include_in_schema=False)
def root():
    """Redirect root path to interactive Swagger documentation."""
    return RedirectResponse(url="/docs")
