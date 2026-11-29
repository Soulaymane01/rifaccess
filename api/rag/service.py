"""RAG chat service: route -> retrieve -> tool -> answer."""

from __future__ import annotations

import json
import uuid
from collections import OrderedDict
from typing import Any

from api.rag import knowledge, llm, tools
from api.rag.entities import get_index
from api.rag.intent import route
from api.rag.schemas import ChatResponse, MapFocus, Source


class RagServiceError(RuntimeError):
    pass


_MAX_SESSIONS = 200
_MAX_TURNS = 5
_sessions: "OrderedDict[str, list[dict[str, Any]]]" = OrderedDict()


def _history(session_id: str) -> list[dict[str, Any]]:
    if session_id in _sessions:
        _sessions.move_to_end(session_id)
        return _sessions[session_id]
    return []


def _remember(session_id: str, message: str, intent, entity) -> None:
    turns = _sessions.setdefault(session_id, [])
    turns.append({
        "message": message,
        "intent": intent.name,
        "params": intent.params,
        "entity": entity,
    })
    _sessions[session_id] = turns[-_MAX_TURNS:]
    _sessions.move_to_end(session_id)
    while len(_sessions) > _MAX_SESSIONS:
        _sessions.popitem(last=False)


def answer(message: str, session_id: str | None = None) -> ChatResponse:
    session_id = session_id or uuid.uuid4().hex
    history = _history(session_id)
    index = get_index()
    scored = index.find(message)
    entities = [entity for entity, _score in scored]
    intent = route(message, entities, history)

    if intent.name == "profile" and intent.entity and intent.entity.kind == "commune":
        communes = [(entity, score) for entity, score in scored if entity.kind == "commune"]
        if communes:
            best_score = communes[0][1]
            close = [entity for entity, score in communes if score >= best_score - 0.001]
            if len(close) > 1:
                names = [
                    f"**{entity.name}**" + ("" if entity.pilot else " (hors pilote)")
                    for entity in close[:5]
                ]
                _remember(session_id, message, intent, None)
                return ChatResponse(
                    answer=(
                        "Plusieurs communes correspondent à votre question : "
                        + ", ".join(names)
                        + ". Précisez laquelle (ou donnez son code) pour obtenir son profil R1."
                    ),
                    facts={"ambiguous_communes": [e.code for e in close[:5]]},
                    tool_calls=["clarify_commune"],
                    session_id=session_id,
                    mode="deterministic",
                )

    if intent.name == "unknown":
        # Try a definition-aware knowledge search before falling back to help.
        if knowledge.search(message, top_k=2):
            intent.name = "definition"
        else:
            intent.name = "help"

    try:
        result = tools.dispatch(intent)
    except Exception as exc:  # noqa: BLE001
        raise RagServiceError(f"Erreur d'accès aux données : {exc}") from exc

    mode = result.mode
    llm_used = False
    answer_text = result.answer

    # The LLM is the explanation layer. Numeric answers stay deterministic so
    # the model cannot alter a count; definitions are rewritten from curated
    # context.
    if intent.name in {"general"} and result.mode == "context":
        context_parts = [result.answer]
        if result.facts:
            context_parts.append("Faits structurés : " + json.dumps(result.facts, ensure_ascii=False)[:4000])
        try:
            answer_text = llm.generate(message, "\n\n".join(context_parts))
            llm_used = True
            mode = "llm"
        except llm.LLMUnavailable:
            mode = "fallback"

    source_models = [
        Source(type=str(s.get("type", "source")), name=str(s.get("name", "")),
               filter=s.get("filter"))
        for s in result.sources
    ]
    focus = None
    if result.map_focus:
        focus = MapFocus(**result.map_focus)

    _remember(session_id, message, intent, intent.entity)

    return ChatResponse(
        answer=answer_text,
        sources=source_models,
        tool_calls=result.tool_calls,
        facts=result.facts,
        map_focus=focus,
        session_id=session_id,
        mode=mode,  # type: ignore[arg-type]
        llm_used=llm_used,
    )


def index_info() -> dict[str, Any]:
    try:
        idx = get_index()
        counts: dict[str, int] = {}
        for e in idx.entities:
            counts[e.kind] = counts.get(e.kind, 0) + 1
        return {"loaded": True, "entities": counts}
    except Exception as exc:  # noqa: BLE001
        return {"loaded": False, "error": str(exc)}


def sessions_count() -> int:
    return len(_sessions)
