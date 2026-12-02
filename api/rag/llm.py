"""Ollama client for the explanation layer.

The LLM never computes a number. It receives a grounded context produced by
`tools.py` and writes a short French answer. If Ollama is unavailable, the
deterministic tool answer is returned unchanged.
"""

from __future__ import annotations

import json

import httpx

from api.rag.config import LLM_TIMEOUT_S, OLLAMA_URL, RAG_MODEL

SYSTEM_PROMPT = """Tu es l'assistant de RifAccess, un outil d'aide à la décision
pour l'accès aux services en milieu rural dans la région Tanger-Tétouan-Al Hoceima
(TTH, Maroc — 8 provinces, avec Chefchaouen comme pilote historique).

Règles strictes :
- Réponds en français, de façon concise et professionnelle.
- Utilise UNIQUEMENT le CONTEXTE fourni. N'invente aucun chiffre, aucune date,
  aucun nom de douar ou de commune.
- Reprends les chiffres exactement comme ils sont écrits. Ne fais pas de calculs.
- Si une donnée est absente ou si la question ne porte pas sur RifAccess,
  réponds exactement : "Je ne peux pas répondre à cette question avec les
  données RifAccess." N'ajoute aucune connaissance générale, aucun chiffre et
  aucun nom de lieu qui ne figure pas dans le CONTEXTE.
- Ne présente jamais les sites comme une recommandation de construction.
- Rappelle, si pertinent, que la validation est faite sur données (desk), pas
  sur le terrain, et que les douars non localisés sont exclus des temps.
- Ne produis pas de SQL, de code ou de tableau brut de données personnelles.
"""


class LLMUnavailable(RuntimeError):
    pass


_OUT_OF_CONTEXT_ANSWER = (
    "Je ne peux pas répondre à cette question avec les données RifAccess."
)

_REFUSAL_MARKERS = (
    "ne concerne pas le contexte",
    "ne mentionne pas",
    "pas dans le contexte",
    "contexte fourni",
    "hors du contexte",
    "hors contexte",
    "je ne peux pas repondre",
    "je ne peux pas répondre",
)


def is_refusal(answer: str) -> bool:
    """Detect a model answer that admits the context does not cover the question."""
    lowered = (answer or "").lower()
    return any(marker in lowered for marker in _REFUSAL_MARKERS)


def available() -> bool:
    try:
        r = httpx.get(f"{OLLAMA_URL}/api/tags", timeout=3)
        return r.status_code == 200
    except Exception:  # noqa: BLE001
        return False


def model_present(model: str = RAG_MODEL) -> bool:
    try:
        r = httpx.get(f"{OLLAMA_URL}/api/tags", timeout=3)
        if r.status_code != 200:
            return False
        names = [m.get("name", "") for m in r.json().get("models", [])]
        return any(name == model or name.split(":")[0] == model.split(":")[0] for name in names)
    except Exception:  # noqa: BLE001
        return False


def _payload(question: str, context: str, *, stream: bool, max_chars: int = 9000) -> dict:
    context = context[:max_chars]
    return {
        "model": RAG_MODEL,
        "stream": stream,
        "keep_alive": "15m",
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": (
                    f"Question de l'utilisateur :\n{question}\n\n"
                    f"CONTEXTE (source de vérité) :\n{context}\n\n"
                    "Réponse en français, en 2 à 5 phrases maximum. "
                    "Si le contexte contient une liste, garde les éléments importants."
                ),
            },
        ],
        "options": {
            "temperature": 0.1,
            "num_ctx": 4096,
            "num_predict": 320,
        },
    }


def _llm_timeout() -> httpx.Timeout:
    return httpx.Timeout(LLM_TIMEOUT_S, connect=5.0)


def generate(question: str, context: str, *, max_chars: int = 9000) -> str:
    payload = _payload(question, context, stream=False, max_chars=max_chars)
    try:
        with httpx.Client(timeout=_llm_timeout()) as client:
            response = client.post(f"{OLLAMA_URL}/api/chat", json=payload)
            response.raise_for_status()
            data = response.json()
        answer = (data.get("message") or {}).get("content", "").strip()
        if not answer:
            raise LLMUnavailable("empty response")
        return answer
    except Exception as exc:  # noqa: BLE001
        raise LLMUnavailable(str(exc)) from exc


def stream(question: str, context: str, *, max_chars: int = 9000):
    """Yield answer tokens from Ollama as they are generated."""
    payload = _payload(question, context, stream=True, max_chars=max_chars)
    try:
        with httpx.Client(timeout=_llm_timeout()) as client:
            with client.stream("POST", f"{OLLAMA_URL}/api/chat", json=payload) as response:
                response.raise_for_status()
                for line in response.iter_lines():
                    if not line:
                        continue
                    data = json.loads(line)
                    if data.get("done"):
                        break
                    chunk = (data.get("message") or {}).get("content", "")
                    if chunk:
                        yield chunk
    except Exception as exc:  # noqa: BLE001
        raise LLMUnavailable(str(exc)) from exc


def status() -> dict:
    is_available = False
    has_model = False
    try:
        r = httpx.get(f"{OLLAMA_URL}/api/tags", timeout=3)
        if r.status_code == 200:
            is_available = True
            names = [m.get("name", "") for m in r.json().get("models", [])]
            has_model = any(
                name == RAG_MODEL or name.split(":")[0] == RAG_MODEL.split(":")[0]
                for name in names
            )
    except Exception:  # noqa: BLE001
        pass
    return {
        "ollama_url": OLLAMA_URL,
        "model": RAG_MODEL,
        "available": is_available,
        "model_present": has_model,
    }
