"""HTTP routes for the RAG backend."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse

from api.rag import db, llm, service
from api.rag.config import RAG_MODEL, RAG_PORT
from api.rag.questions import QUESTIONS
from api.rag.schemas import ChatRequest, ChatResponse, QuestionItem, RagHealth

router = APIRouter(prefix="/api/v1", tags=["RAG Chat"])


@router.get("/health", response_model=RagHealth)
@router.get("/rag/health", response_model=RagHealth)
def health() -> RagHealth:
    db_status = db.health()
    return RagHealth(
        status="ok" if db_status.get("status") == "ok" else "degraded",
        database={**db_status, "name": db.database_name()},
        llm=llm.status(),
        index=service.index_info(),
        model=RAG_MODEL,
        port=RAG_PORT,
        sessions=service.sessions_count(),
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


@router.post("/chat/stream")
def chat_stream(request: ChatRequest):
    """Stream a chat answer as Server-Sent Events.

    Events: meta, token, replace, done, error.
    """
    return StreamingResponse(
        service.stream_answer(request.message, request.session_id),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.delete("/rag/sessions/{session_id}")
def reset_session(session_id: str) -> dict[str, bool]:
    return {"deleted": service.reset_session(session_id)}


@router.post("/rag/reload")
def reload_rag() -> dict:
    """Refresh entity index and scope cache from PostGIS after a db-reload."""
    try:
        return service.reload()
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(
            status_code=503,
            detail=f"Impossible de recharger l'index RAG depuis PostGIS : {exc}",
        ) from exc


@router.get("/rag/questions", response_model=list[QuestionItem])
def questions() -> list[QuestionItem]:
    return [QuestionItem(**q) for q in QUESTIONS]
