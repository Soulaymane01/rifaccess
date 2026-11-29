# RAG API reference

**Service:** `api/rag_main.py` — standalone FastAPI app
**Version:** `0.2.0`
**Default port:** `8001` (tested on `8002` while another local app owns `8001`)
**Base path:** `/api/v1`
**Content type:** `application/json`; streaming uses `text/event-stream`
**Authentication:** none — local/demo service
**OpenAPI:** `/docs` (Swagger UI), `/redoc`

> Related docs: [overview](rag-backend.md) · [operations](rag-operations.md) ·
> [evaluation](rag-evaluation.md) · [development](rag-development.md) ·
> [data contract](rag-data-contract.md)

---

## 1. Endpoints

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/api/v1/chat` | Full JSON answer |
| `POST` | `/api/v1/chat/stream` | Server-Sent Events answer |
| `GET` | `/api/v1/health` | PostGIS, Ollama, index and session status |
| `GET` | `/api/v1/rag/questions` | 32-question evaluation set |
| `DELETE` | `/api/v1/rag/sessions/{session_id}` | Clear short-term conversation memory |
| `GET` | `/docs` | Swagger UI |
| `GET` | `/redoc` | ReDoc |
| `GET` | `/` | Redirect to `/docs` |

All identifiers are strings. `douar_code` and `commune_code` may contain
leading zeros; never parse them as integers.

---

## 2. `POST /api/v1/chat`

### Request

```json
{
  "message": "Combien de personnes sont au-delà de 60 min à Tassift ?",
  "session_id": "optional-client-session"
}
```

| Field | Type | Required | Constraints |
|---|---|---|---|
| `message` | string | yes | 1–1000 characters |
| `session_id` | string or null | no | max 100 characters; generated if omitted |

### Response

```json
{
  "answer": "Pour le seuil de **60 min** (centre de santé) à Tassift : ...",
  "sources": [
    {"type": "postgis", "name": "r1_villages", "filter": "threshold=60"}
  ],
  "tool_calls": ["aggregate_coverage"],
  "facts": {
    "n": 20,
    "population": 6924.0,
    "covered": 3155.0,
    "beyond": 977.0,
    "missing_n": 5,
    "missing_pop": 2792.0,
    "threshold": 60,
    "service": "health",
    "coverage_pct": 76.355
  },
  "map_focus": null,
  "session_id": "5a3bd098ac83497595a200aa5da3653f",
  "mode": "deterministic",
  "llm_used": false,
  "suggestions": [
    "Quels sont les 5 douars les plus isolés par EARI ?",
    "Quel est le plan 8M/60 équilibré ?",
    "Quelles sont les limites du système ?"
  ]
}
```

| Field | Type | Meaning |
|---|---|---|
| `answer` | string | Markdown answer. Numbers come from fixed SQL tools. |
| `sources` | list | Evidence. `type` is `postgis`, `knowledge`, `model`, `file` or `policy`. |
| `tool_calls` | list[string] | Deterministic tool(s) used, e.g. `aggregate_coverage`. |
| `facts` | object | Structured tool output for UI/debugging; shape is tool-specific. |
| `map_focus` | object or null | Map action and identifiers (see below). |
| `session_id` | string | Conversation key to reuse for follow-ups. |
| `mode` | enum | `deterministic`, `context`, `llm`, `fallback` (see below). |
| `llm_used` | bool | `true` only when Ollama produced the final text. |
| `suggestions` | list[string] | Up to 3 deterministic follow-up questions. |

### `mode` semantics

| Mode | Meaning |
|---|---|
| `deterministic` | A parameterized SQL tool produced the answer. No LLM. |
| `context` | Curated knowledge chunks were returned verbatim. No LLM. |
| `llm` | Ollama rewrote the grounded context into the final answer. |
| `fallback` | The LLM was needed but unavailable, refused, or produced an empty answer; a deterministic fallback was returned. |

`llm_used: false` is normal for counts, profiles, scenarios, definitions and
help. It does not mean the service is broken.

### `sources`

| `type` | Examples | Meaning |
|---|---|---|
| `postgis` | `r1_villages`, `r1_communes`, `facilities_tth`, `r2_sites` | SQL table and optional filter |
| `knowledge` | `EARI — Effective Access & Resilience Index` | Curated knowledge chunk |
| `model` | `m1_village_access`, `m2_site_suitability` | Model-card/metrics source |
| `file` | `output/handoff/manifest.json` | Project artifact |
| `policy` | `MANIFEST_LOCAL.csv / D-013` | Data-policy source |

### `map_focus`

```json
{
  "action": "highlight_and_fly",
  "douar_codes": ["1510911201009"],
  "commune_codes": ["11510713"],
  "facility_ids": [],
  "site_ids": [],
  "bbox": [-5.113, 35.055, -4.710, 35.385]
}
```

| Field | Meaning |
|---|---|
| `action` | `highlight_and_fly` or `fly` |
| `douar_codes` | Located douars to highlight |
| `commune_codes` | Communes involved |
| `facility_ids` | Facility IDs, when relevant |
| `site_ids` | R2 selected site IDs, when relevant |
| `bbox` | `[west, south, east, north]` in EPSG:4326, or null |

`map_focus` is `null` when there is nothing to map (aggregates, definitions,
unlocated douars, outside-pilot communes).

### Follow-up sessions

- The service keeps the last **5 turns** per `session_id`.
- A scenario follow-up such as `Et en équité d'abord ?` reuses the previous
  budget, threshold and service.
- A douar/commune follow-up such as `Et à Tassift ?` reuses the previous
  entity and service.
- Sessions expire after **2 hours** (configurable) and are capped at
  **200** (configurable).
- `DELETE /api/v1/rag/sessions/{id}` clears a conversation.

---

## 3. `POST /api/v1/chat/stream` — SSE

`EventSource` only supports `GET`; use `fetch` with a readable stream (or
`httpx` in Python). The endpoint returns `text/event-stream`.

### Event sequence

| Event | Data | Meaning |
|---|---|---|
| `meta` | `session_id`, `mode`, `llm_used`, `sources`, `tool_calls`, `facts`, `map_focus`, `suggestions` | Sent first. `mode` is the intended mode (`llm` when the model will be called). |
| `token` | `{"text": "..."}` | One chunk. Concatenate in order. |
| `replace` | `{"text": "..."}` | Replace the accumulated text (guard refusal or LLM failure). |
| `done` | Full `ChatResponse` | **Authoritative final answer.** Use `done.answer`, not the concatenation, if they differ. |
| `error` | `{"detail": "..."}` | Data-access failure before an answer. |

### Raw example

```
event: meta
data: {"session_id":"...","mode":"llm","llm_used":false,"sources":[...],"suggestions":[...]}

event: token
data: {"text":"RifAccess"}

event: token
data: {"text":" est"}

event: replace
data: {"text":"Je ne peux pas répondre à cette question avec les données RifAccess."}

event: done
data: {"answer":"...","mode":"fallback","llm_used":false,...}
```

### Python client

```python
import json
import httpx

with httpx.stream(
    "POST",
    "http://localhost:8002/api/v1/chat/stream",
    json={"message": "What is RifAccess?"},
    timeout=180,
) as response:
    response.raise_for_status()
    event = None
    for line in response.iter_lines():
        if line.startswith("event: "):
            event = line[7:]
        elif line.startswith("data: "):
            payload = json.loads(line[6:])
            if event == "token":
                print(payload["text"], end="", flush=True)
            elif event == "done":
                final = payload
                break
```

### JavaScript client

```js
const response = await fetch("http://localhost:8002/api/v1/chat/stream", {
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify({ message, session_id }),
});

const reader = response.body.getReader();
const decoder = new TextDecoder();
let buffer = "";

while (true) {
  const { value, done } = await reader.read();
  if (done) break;
  buffer += decoder.decode(value, { stream: true });

  let boundary;
  while ((boundary = buffer.indexOf("\n\n")) !== -1) {
    const block = buffer.slice(0, boundary);
    buffer = buffer.slice(boundary + 2);
    let event = "message";
    let data = "";
    for (const line of block.split("\n")) {
      if (line.startsWith("event: ")) event = line.slice(7);
      if (line.startsWith("data: ")) data += line.slice(6);
    }
    if (!data) continue;
    const payload = JSON.parse(data);
    if (event === "token") appendText(payload.text);
    if (event === "replace") replaceText(payload.text);
    if (event === "done") finish(payload); // authoritative
  }
}
```

### Streaming guarantees

- Deterministic answers emit one `token` containing the full answer, then
  `done`; there is no latency benefit, but the client code path is identical.
- LLM answers emit many small tokens. Ollama tokens can be sub-word fragments;
  concatenate them in order.
- The final `done.answer` is authoritative and is the value to store or render.
- If the model admits the context does not cover the question, the service
  emits `replace` and `done.mode = "fallback"`.
- If Ollama fails, the service emits `replace` with the deterministic fallback
  and still finishes with `done`.

---

## 4. `GET /api/v1/health`

Example:

```json
{
  "status": "ok",
  "database": {
    "status": "ok",
    "postgis_version": "3.4 USE_GEOS=1 USE_PROJ=1 USE_STATS=1",
    "tables": {
      "r1_villages": 792,
      "r1_communes": 27,
      "douars_geolocated": 3017,
      "facilities_tth": 1502,
      "r2_plans": 27,
      "r2_sites": 54,
      "school_plans": 27,
      "school_sites": 54
    },
    "name": "localhost:5433/rifaccess"
  },
  "llm": {
    "ollama_url": "http://localhost:11434",
    "model": "qwen2.5-coder:7b",
    "available": true,
    "model_present": true
  },
  "index": {
    "loaded": true,
    "entities": {"douar": 3017, "commune": 146, "facility": 1502}
  },
  "model": "qwen2.5-coder:7b",
  "port": 8002,
  "sessions": 3
}
```

`status` is `ok` only when PostGIS answers. `llm.available` and
`llm.model_present` are independent; an LLM outage degrades explanation
quality but does not break numeric queries.

---

## 5. `GET /api/v1/rag/questions`

Returns the 32-question French/English evaluation set. Each item includes the
expected `tools` and `mode`:

```json
{
  "id": "q01",
  "question": "Combien de douars compte le pilote de Chefchaouen ?",
  "intent": "aggregate",
  "check": "792",
  "tools": ["count_douars"],
  "mode": "deterministic"
}
```

See [rag-evaluation.md](rag-evaluation.md) for the full methodology.

---

## 6. `DELETE /api/v1/rag/sessions/{session_id}`

```json
{"deleted": true}
```

`deleted` is `false` if the session was unknown or already expired. Resetting a
session does not delete any data or logs.

---

## 7. Errors

| Status | When | Body |
|---|---|---|
| `422` | Invalid request (empty message, too long, bad session id) | FastAPI validation detail |
| `503` | PostGIS unavailable or a tool query fails | `{"detail": "Erreur d'accès aux données... Vérifiez que PostGIS..."}` |
| `200` + SSE `error` event | Data failure after the stream started | `{"detail": "..."}` |

The RAG service does not accept free-form SQL and does not expose database
write operations. Session reset only clears in-memory conversation state.

---

## 8. CORS and deployment assumptions

Default allowed origins:

```
http://localhost:3000
http://127.0.0.1:3000
http://localhost:5173
http://127.0.0.1:5173
http://localhost:5175
http://127.0.0.1:5175
http://localhost:8001
http://127.0.0.1:8001
http://localhost:8002
http://127.0.0.1:8002
```

Override with `RIFACCESS_CORS_ORIGINS` (comma-separated). There is no
authentication or rate limiting; keep the service on localhost/trusted networks
until an auth layer is added.

---

## 9. Versioning

- API prefix: `/api/v1`
- Service version: `0.2.0`
- The response contract is additive: new fields (`suggestions`,
  `map_focus.site_ids`) default safely for older clients.
- Breaking changes should bump the service version and be documented here.
