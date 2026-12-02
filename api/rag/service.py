"""RAG chat service: route -> retrieve -> tool -> answer.

The service supports both a normal JSON response and an SSE stream. In both
cases the numbers and definitions come from the deterministic tools; the LLM
is only used for open-ended explanations.
"""

from __future__ import annotations

import json
import threading
import time
import uuid
from collections import OrderedDict
from dataclasses import dataclass
from typing import Any

from api.rag import knowledge, llm, tools
from api.rag.entities import get_index, reload_index
from api.rag.intent import looks_in_scope, route
from api.rag.config import MAX_SESSIONS, SESSION_TTL_S
from api.rag.schemas import ChatResponse, MapFocus, Source
from api.rag.suggestions import suggestions_for


class RagServiceError(RuntimeError):
    pass


OUT_OF_CONTEXT_ANSWER = (
    "Je ne peux pas répondre à cette question avec les données RifAccess. "
    "Je réponds sur les douars, l'accès aux services, les scénarios R2, "
    "les modèles M1/M2 et les limites du projet."
)

_MAX_SESSIONS = MAX_SESSIONS
_MAX_TURNS = 5
_SESSION_TTL_S = SESSION_TTL_S
_SESSIONS_LOCK = threading.Lock()
_sessions: "OrderedDict[str, dict[str, Any]]" = OrderedDict()


@dataclass
class PreparedAnswer:
    session_id: str
    question: str
    intent: Any
    result: tools.ToolResult
    llm_context: str
    llm_needed: bool


def _history(session_id: str) -> list[dict[str, Any]]:
    with _SESSIONS_LOCK:
        entry = _sessions.get(session_id)
        if not entry:
            return []
        if time.time() - float(entry.get("updated_at", 0)) > _SESSION_TTL_S:
            _sessions.pop(session_id, None)
            return []
        _sessions.move_to_end(session_id)
        return list(entry.get("turns", []))


def _serialize_entity(entity: Any) -> dict[str, Any] | None:
    if entity is None:
        return None
    if isinstance(entity, dict):
        return entity
    return {
        "kind": entity.kind,
        "code": entity.code,
        "name": entity.name,
        "name_ar": entity.name_ar,
        "commune": entity.commune,
        "province": entity.province,
        "confidence": entity.confidence,
        "lat": entity.lat,
        "lon": entity.lon,
        "pilot": entity.pilot,
        "in_r1": entity.in_r1,
    }


def _remember(session_id: str, message: str, intent, entity) -> None:
    with _SESSIONS_LOCK:
        entry = _sessions.get(session_id) or {"turns": []}
        turns = list(entry.get("turns", []))
        turns.append({
            "message": message,
            "intent": intent.name,
            "params": intent.params,
            "entity": _serialize_entity(entity),
        })
        _sessions[session_id] = {
            "turns": turns[-_MAX_TURNS:],
            "updated_at": time.time(),
        }
        _sessions.move_to_end(session_id)
        while len(_sessions) > _MAX_SESSIONS:
            _sessions.popitem(last=False)


def reset_session(session_id: str) -> bool:
    with _SESSIONS_LOCK:
        return _sessions.pop(session_id, None) is not None


def _prepare(message: str, session_id: str | None = None) -> PreparedAnswer:
    session_id = session_id or uuid.uuid4().hex
    history = _history(session_id)
    try:
        index = get_index()
        scored = index.find(message)
        entities = [entity for entity, _score in scored]
        intent = route(message, entities, history)
    except Exception as exc:  # noqa: BLE001
        raise RagServiceError(f"Erreur de chargement de l'index ou du routage : {exc}") from exc

    if intent.name == "general" and not looks_in_scope(message):
        intent.name = "off_topic"

    if intent.name == "profile" and intent.entity and intent.entity.kind == "commune":
        communes = [(entity, score) for entity, score in scored if entity.kind == "commune"]
        if communes:
            best_score = communes[0][1]
            close = [entity for entity, score in communes if score >= best_score - 0.001]
            if len(close) > 1:
                names = [
                    f"**{entity.name}**"
                    + (f" ({entity.province})" if entity.province else "")
                    + ("" if entity.in_r1 else " (commune urbaine)")
                    for entity in close[:5]
                ]
                intent.name = "clarify_commune"
                intent.entities = []
                result = tools.ToolResult(
                    answer=(
                        "Plusieurs communes correspondent à votre question : "
                        + ", ".join(names)
                        + ". Précisez laquelle (ou donnez son code) pour obtenir son profil R1."
                    ),
                    facts={"ambiguous_communes": [e.code for e in close[:5]]},
                    tool_calls=["clarify_commune"],
                )
                return PreparedAnswer(session_id, message, intent, result, "", False)

    if intent.name == "profile" and intent.entity and intent.entity.kind == "douar":
        douars = [(entity, score) for entity, score in scored if entity.kind == "douar"]
        if douars:
            best_score = douars[0][1]
            close = [entity for entity, score in douars if score >= best_score - 0.001]
            if len(close) > 1:
                choices = [
                    f"**{e.name}** ({e.commune or e.province}, {e.province or ''}, code `{e.code}`)"
                    if e.province and e.commune and e.province != e.commune
                    else f"**{e.name}** ({e.commune or e.province}, code `{e.code}`)"
                    for e in close[:5]
                ]
                intent.name = "clarify_douar"
                intent.entities = []
                result = tools.ToolResult(
                    answer=(
                        "Plusieurs douars portent un nom proche : "
                        + ", ".join(choices)
                        + ". Précisez la commune ou le code du douar."
                    ),
                    facts={"ambiguous_douars": [e.code for e in close[:5]]},
                    tool_calls=["clarify_douar"],
                )
                return PreparedAnswer(session_id, message, intent, result, "", False)

    if intent.name == "unknown":
        # Retrieve curated knowledge first; if nothing matches but the question
        # is on-topic, let the LLM answer from the compact project context.
        if not looks_in_scope(message):
            intent.name = "off_topic"
        elif knowledge.search(message, top_k=2):
            intent.name = "definition"
        elif llm.available():
            intent.name = "general_fallback"
            intent.params["fallback"] = True
        else:
            intent.name = "help"
            intent.params["unrecognized"] = True

    try:
        result = tools.dispatch(intent)
    except Exception as exc:  # noqa: BLE001
        raise RagServiceError(f"Erreur d'accès aux données : {exc}") from exc

    context_parts = [result.answer]
    if result.facts:
        context_parts.append(
            "Faits structurés : "
            + json.dumps(result.facts, ensure_ascii=False, default=str)[:4000]
        )
    llm_needed = intent.name in {"general", "general_fallback"} and result.mode == "context"
    return PreparedAnswer(
        session_id=session_id,
        question=message,
        intent=intent,
        result=result,
        llm_context="\n\n".join(context_parts),
        llm_needed=llm_needed,
    )


def _sources(result: tools.ToolResult) -> list[Source]:
    return [
        Source(
            type=str(source.get("type", "source")),
            name=str(source.get("name", "")),
            filter=source.get("filter"),
        )
        for source in result.sources
    ]


def _response(prepared: PreparedAnswer, text: str, mode: str, llm_used: bool) -> ChatResponse:
    result = prepared.result
    focus = MapFocus(**result.map_focus) if result.map_focus else None
    _remember(prepared.session_id, prepared.question, prepared.intent, prepared.intent.entity)
    return ChatResponse(
        answer=text,
        sources=_sources(result),
        tool_calls=result.tool_calls,
        facts=result.facts,
        map_focus=focus,
        session_id=prepared.session_id,
        mode=mode,  # type: ignore[arg-type]
        llm_used=llm_used,
        suggestions=suggestions_for(prepared.intent, result),
    )


def _meta(prepared: PreparedAnswer, mode: str, llm_used: bool) -> dict[str, Any]:
    result = prepared.result
    return {
        "session_id": prepared.session_id,
        "mode": mode,
        "llm_used": llm_used,
        "sources": [source.model_dump() for source in _sources(result)],
        "tool_calls": result.tool_calls,
        "facts": result.facts,
        "map_focus": result.map_focus,
        "suggestions": suggestions_for(prepared.intent, result),
    }


def answer(message: str, session_id: str | None = None) -> ChatResponse:
    prepared = _prepare(message, session_id)
    mode = prepared.result.mode
    llm_used = False
    answer_text = prepared.result.answer

    # The LLM is the explanation layer. Numeric answers stay deterministic so
    # the model cannot alter a count; definitions are rewritten from curated
    # context.
    if prepared.llm_needed:
        try:
            answer_text = llm.generate(prepared.question, prepared.llm_context)
            if llm.is_refusal(answer_text):
                answer_text = OUT_OF_CONTEXT_ANSWER
                mode = "fallback"
            else:
                llm_used = True
                mode = "llm"
        except llm.LLMUnavailable:
            mode = "fallback"

    return _response(prepared, answer_text, mode, llm_used)


def _sse(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False, default=str)}\n\n"


def stream_answer(message: str, session_id: str | None = None):
    """Yield Server-Sent Events for a chat answer.

    Event sequence:
      meta    -> session, sources, facts, map_focus, suggestions, initial mode
      token   -> one text chunk (possibly many)
      replace -> optional authoritative replacement after a guard/LLM failure
      done    -> final ChatResponse payload (authoritative answer)
      error   -> data access failure before any answer
    """
    try:
        prepared = _prepare(message, session_id)
    except RagServiceError as exc:
        yield _sse("error", {"detail": str(exc)})
        return

    initial_mode = "llm" if prepared.llm_needed else prepared.result.mode
    yield _sse("meta", _meta(prepared, initial_mode, False))

    if not prepared.llm_needed:
        text = prepared.result.answer
        yield _sse("token", {"text": text})
        final = _response(prepared, text, prepared.result.mode, False)
        yield _sse("done", final.model_dump())
        return

    chunks: list[str] = []
    try:
        for chunk in llm.stream(prepared.question, prepared.llm_context):
            chunks.append(chunk)
            yield _sse("token", {"text": chunk})
    except llm.LLMUnavailable:
        text = prepared.result.answer
        yield _sse("replace", {"text": text})
        final = _response(prepared, text, "fallback", False)
        yield _sse("done", final.model_dump())
        return
    except Exception as exc:  # noqa: BLE001
        yield _sse("error", {"detail": str(exc)})
        return

    text = "".join(chunks).strip()
    if not text:
        text = prepared.result.answer
        yield _sse("replace", {"text": text})
        final = _response(prepared, text, "fallback", False)
    elif llm.is_refusal(text):
        text = OUT_OF_CONTEXT_ANSWER
        yield _sse("replace", {"text": text})
        final = _response(prepared, text, "fallback", False)
    else:
        final = _response(prepared, text, "llm", True)
    yield _sse("done", final.model_dump())


def index_info() -> dict[str, Any]:
    try:
        idx = get_index()
        counts: dict[str, int] = {}
        for entity in idx.entities:
            counts[entity.kind] = counts.get(entity.kind, 0) + 1
        return {"loaded": True, "entities": counts}
    except Exception as exc:  # noqa: BLE001
        return {"loaded": False, "error": str(exc)}


def sessions_count() -> int:
    with _SESSIONS_LOCK:
        return len(_sessions)


def reload() -> dict[str, Any]:
    """Reload the entity index and live scope counts from PostGIS."""
    idx = reload_index()
    scope = knowledge.get_scope(force=True)
    counts: dict[str, int] = {}
    for entity in idx.entities:
        counts[entity.kind] = counts.get(entity.kind, 0) + 1
    return {"reloaded": True, "entities": counts, "scope": scope}
