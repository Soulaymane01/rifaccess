"""Pydantic schemas for the RAG API."""

from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, Field, field_validator


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=1000)
    session_id: Optional[str] = Field(None, max_length=100)

    @field_validator("session_id")
    @classmethod
    def _validate_session_id(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            return None
        if ".." in cleaned or "/" in cleaned or "\\" in cleaned or "\x00" in cleaned:
            raise ValueError("Invalid session_id")
        return cleaned


class Source(BaseModel):
    type: str
    name: str
    filter: Optional[str] = None


class MapFocus(BaseModel):
    action: Literal["highlight_and_fly", "fly"] = "highlight_and_fly"
    douar_codes: list[str] = []
    commune_codes: list[str] = []
    facility_ids: list[str] = []
    site_ids: list[str] = []
    bbox: Optional[list[float]] = None


class ChatResponse(BaseModel):
    answer: str
    sources: list[Source] = []
    tool_calls: list[str] = []
    facts: dict[str, Any] = {}
    map_focus: Optional[MapFocus] = None
    session_id: str
    mode: Literal["deterministic", "llm", "context", "fallback"] = "deterministic"
    llm_used: bool = False
    suggestions: list[str] = []


class RagHealth(BaseModel):
    status: str
    database: dict[str, Any]
    llm: dict[str, Any]
    index: dict[str, Any]
    model: str
    port: int
    sessions: int = 0


class QuestionItem(BaseModel):
    id: str
    question: str
    intent: str
    check: str
    tools: list[str] = []
    mode: str = "deterministic"
