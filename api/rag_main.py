"""RifAccess RAG backend — standalone FastAPI app on port 8001.

Run:
    .venv/bin/uvicorn api.rag_main:app --host 0.0.0.0 --port 8001

This app is deliberately separate from the main API on port 8000. It only
exposes the chat/RAG routes and uses read-only PostGIS access.
"""

from __future__ import annotations

import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse

from api.rag.config import CORS_ORIGINS, RAG_HOST, RAG_PORT
from api.rag.router import router

app = FastAPI(
    title="RifAccess RAG API",
    description=(
        "Assistant RAG pour les résultats R1/R2, les modèles M1/M2, "
        "les scénarios et les limites du projet RifAccess. "
        "Endpoints JSON et Server-Sent Events (SSE)."
    ),
    version="0.2.0",
    docs_url="/docs",
    redoc_url="/redoc",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(router)


@app.get("/", include_in_schema=False)
def root():
    return RedirectResponse(url="/docs")


if __name__ == "__main__":
    uvicorn.run("api.rag_main:app", host=RAG_HOST, port=RAG_PORT, reload=False)
