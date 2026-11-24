"""Main FastAPI application entrypoint."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse

from api.routers import communes, douars, facilities, meta, scenarios

app = FastAPI(
    title="RifAccess API",
    description=(
        "Territorial access diagnosis, rural isolation metrics, and infrastructure "
        "decision support API for the Tanger-Tétouan-Al Hoceima region (Morocco)."
    ),
    version="0.1.0",
    docs_url="/docs",
    redoc_url="/redoc",
)

# Enable CORS for frontend applications (Next.js dashboard)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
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

# Also bind /villages and /scenarios at root level for dashboard convenience
app.include_router(douars.router, include_in_schema=False)
app.include_router(scenarios.router, include_in_schema=False)


@app.get("/", include_in_schema=False)
def root():
    """Redirect root path to interactive Swagger documentation."""
    return RedirectResponse(url="/docs")
