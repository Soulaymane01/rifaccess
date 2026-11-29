"""HTTP routes for the RAG backend."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from api.rag import db, llm, service
from api.rag.config import RAG_MODEL, RAG_PORT
from api.rag.questions import QUESTIONS
from api.rag.schemas import ChatRequest, ChatResponse, QuestionItem, RagHealth

router = APIRouter(prefix="/api/v1", tags=["RAG Chat"])


@router.get("/health", response_model=RagHealth)
def health() -> RagHealth:
    db_status = db.health()
    return RagHealth(
        status="ok" if db_status.get("status") == "ok" else "degraded",
        database={**db_status, "name": db.database_name()},
        llm=llm.status(),
        index=service.index_info(),
        model=RAG_MODEL,
        port=RAG_PORT,
    )


@router.post("/chat", response_model=ChatResponse)
def chat(request: ChatRequest) -> ChatResponse:
    try:
        return service.answer(request.message, request.session_id)
    except service.RagServiceError as exc:
        raise HTTPException(
            status_code=503,
            detail=(
                f"{exc}. Vérifiez que PostGIS est accessible sur le port 5433 "
                "et que les tables du handoff sont chargées."
            ),
        ) from exc


@router.get("/rag/questions", response_model=list[QuestionItem])
def questions() -> list[QuestionItem]:
    return [QuestionItem(**q) for q in QUESTIONS]
