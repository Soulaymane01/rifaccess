# RAG operations guide

**Service:** `api/rag_main.py` (FastAPI + Uvicorn)
**Default port:** `8001`; tested on `8002` on this machine
**Dependencies:** Python 3.11 `.venv`, PostGIS on `5433`, Ollama on `11434`
**State:** read-only database access; conversation memory is in-process

> Related docs: [overview](rag-backend.md) · [API](rag-api.md) ·
> [evaluation](rag-evaluation.md) · [development](rag-development.md) ·
> [data contract](rag-data-contract.md)

---

## 1. Prerequisites

| Component | Expected |
|---|---|
| Python | 3.11 (`.venv`) |
| Packages | `fastapi`, `uvicorn`, `sqlalchemy`, `psycopg`, `httpx`, `scikit-learn` (already in `requirements.txt`) |
| PostGIS | `localhost:5433`, database `rifaccess` |
| Ollama | `http://localhost:11434` |
| Model | `qwen2.5-coder:7b` (or override `RAG_MODEL`) |
| Data | handoff tables loaded (`r1_villages`, `r1_communes`, `r2_*`, `school_*`) |

Verify:

```bash
cd /home/soulaymane/dev/Hackathons/Datathon

ss -ltn | grep -E ':5433|:8001|:8002|:11434'
ollama list
make db-check
```

---

## 2. Start and stop

```bash
# Documented default: 8001
make rag-api

# On this machine 8001 is occupied by another PHP app
make rag-api RAG_PORT=8002
```

Equivalent Uvicorn command:

```bash
PYTHONPATH=src:. .venv/bin/python -m uvicorn api.rag_main:app \
  --host 0.0.0.0 --port 8002
```

Background example:

```bash
PYTHONPATH=src:. RAG_PORT=8002 \
  nohup .venv/bin/python -m uvicorn api.rag_main:app \
  --host 0.0.0.0 --port 8002 \
  >/tmp/opencode/rag-api.log 2>&1 &
echo $! >/tmp/opencode/rag-api.pid
```

Stop:

```bash
kill "$(cat /tmp/opencode/rag-api.pid)"
```

Do not use `pkill -f "uvicorn api.rag_main"` in a shell whose own command line
contains that string; it can kill the shell. Use the PID file or `ss -ltnp`.

### Health check

```bash
curl -s http://localhost:8002/api/v1/health | python3 -m json.tool
```

Expected: `status: "ok"`, `database.status: "ok"`, `llm.available: true`,
`llm.model_present: true`, `index.loaded: true`.

---

## 3. Port conflict (this machine)

Port `8001` is currently held by an unrelated PHP app:

```
/usr/bin/php -S 127.0.0.1:8001 ... /tmp/accommity-platform/backend/public
```

The RAG service defaults to `8001` in code, Makefile and docs, but was tested
on **8002**. Either stop the PHP process or keep using:

```bash
make rag-api RAG_PORT=8002
make rag-eval RAG_PORT=8002
```

---

## 4. Configuration

All settings are environment variables read at process start.

| Variable | Default | Purpose |
|---|---|---|
| `RAG_HOST` | `0.0.0.0` | Uvicorn bind address |
| `RAG_PORT` | `8001` | Uvicorn port |
| `RAG_MODEL` | `qwen2.5-coder:7b` | Ollama model name |
| `OLLAMA_URL` | `http://localhost:11434` | Ollama base URL |
| `RIFACCESS_DB` | project `db_url()` (`postgresql+psycopg://rifaccess:rifaccess@localhost:5433/rifaccess`) | Database URL |
| `RAG_LLM_TIMEOUT_S` | `120` | Ollama request timeout |
| `RAG_SESSION_TTL_S` | `7200` | Session TTL in seconds |
| `RAG_MAX_SESSIONS` | `200` | In-memory session cap |
| `RIFACCESS_CORS_ORIGINS` | localhost 3000/5173/5175/8001/8002 | Comma-separated CORS origins |

The service enforces a read-only Postgres session:

```
-c default_transaction_read_only=on
```

There is no database write path and no free-form SQL endpoint. Session reset
only clears in-memory conversation state.

---

## 5. Model management

Check available models:

```bash
ollama list
curl -s http://localhost:11434/api/tags | python3 -m json.tool
```

Current model choice: **`qwen2.5-coder:7b`**.

Benchmark on French explanation prompts with the project context:

| Model | Warm latency | Cold start | Outcome |
|---|---:|---:|---|
| `qwen2.5-coder:7b` | 9.8–21.3 s | ~21 s | kept |
| `gemma3:4b` | 7.2–7.5 s | ~86 s | faster warm, too slow cold |
| `deepseek-r1:8b` | 38–132 s | — | rejected (slow, empty content) |

The client sets `keep_alive: "15m"` so the model stays loaded between requests.
The first request after a long idle period pays the cold-start cost.

Switch models without code changes:

```bash
RAG_MODEL=gemma3:4b make rag-api RAG_PORT=8002
```

Numeric answers do not use the model. An LLM outage only affects open-ended
explanations; `mode` becomes `fallback`.

---

## 6. Database and data refresh

The service reads these tables (read-only):

| Table | Rows |
|---|---:|
| `r1_villages` | 792 |
| `r1_communes` | 27 |
| `douars_geolocated` | 3,017 |
| `facilities_tth` | 1,502 |
| `r2_plans` / `r2_sites` | 27 / 54 |
| `school_plans` / `school_sites` | 27 / 54 |
| `tth_communes` | 146 |

After a data reload:

```bash
make db-reload
# restart the RAG service (see below)
```

**Restart is required.** `knowledge.SCOPE`, model metrics, `KNOWLEDGE` texts and
the entity index are built at process import. There is no refresh endpoint yet;
a stale process can report old counts after a reload.

The RAG service reads from the same PostGIS instance as the main API on `8000`;
it does not write to it and does not require the main API to be running.

---

## 7. Sessions

- In-memory, keyed by `session_id`.
- Last 5 turns retained.
- 2-hour TTL (`RAG_SESSION_TTL_S`).
- 200-session cap (`RAG_MAX_SESSIONS`).
- Restarting the service clears all sessions.
- `DELETE /api/v1/rag/sessions/{id}` clears one session.
- No long-term/persistent memory.

The `health.sessions` field shows the current count. It includes sessions
created by evaluation runs; they expire automatically.

---

## 8. Performance expectations

| Path | Typical |
|---|---:|
| Counts, profiles, scenarios, comparisons | 0.2–0.7 s |
| Definition (`context`) | 0.2–0.4 s |
| LLM explanation (non-streaming) | 9–21 s warm; ~21 s cold |
| LLM streaming | first token after model warm-up; full answer similar to non-streaming |
| First knowledge search after process start | slightly slower (lazy TF-IDF fit) |

The SSE endpoint improves perceived latency, not total generation time.
Numeric answers are intentionally fast and exact.

---

## 9. Troubleshooting

| Symptom | Likely cause | Fix |
|---|---|---|
| `Address already in use` on `8001` | PHP app or another server | Use `RAG_PORT=8002` or stop the other process |
| `health.status: "degraded"` | PostGIS unavailable | Check port `5433`, credentials, `make db-check` |
| `llm.available: false` | Ollama not running | Start Ollama (`ollama serve`) and recheck `/api/tags` |
| `llm.model_present: false` | Model missing | Install/pull the model or set `RAG_MODEL` to an installed one |
| LLM answers take ~20 s | Cold model load | Wait; subsequent calls use `keep_alive: "15m"` |
| `tool_calls: ["help"]` | Greeting, capability question, or unrecognized phrasing | Ask an open-ended project question (`Présente-moi le projet`) or a supported family |
| `mode: "fallback"` | Ollama error, empty response, or guard refusal | Check `health.llm`; numeric answers still work |
| Numeric answer looks stale after `make db-reload` | Process built data at import | Restart the RAG service |
| `503` on chat | Tool query failed | Check PostGIS and table counts; the response says so |
| CORS error in browser | Origin not allowed | Add it to `RIFACCESS_CORS_ORIGINS` and restart |
| SSE events arrive only at the end | Proxy buffering | Disable buffering; the service sends `X-Accel-Buffering: no` |
| Empty/garbled LLM answer | Model issue | Check Ollama logs, try a shorter question, restart the model |

Useful commands:

```bash
curl -s http://localhost:8002/api/v1/health | python3 -m json.tool
curl -s http://localhost:11434/api/tags | python3 -m json.tool
ss -ltnp | grep -E ':8001|:8002|:5433|:11434'
tail -50 /tmp/opencode/rag-api.log
make test
make rag-eval RAG_PORT=8002
```

---

## 10. Security and data policy

- Database sessions are **read-only** at the Postgres level.
- The LLM never writes SQL and never receives a database cursor.
- All SQL is fixed and parameterized; there is no free-SQL endpoint.
- Raw HCP/`data_supp` rows and Excel exports are refused by policy (`D-013`).
- Answers must not claim field validation; validation is **desk only**.
- Unlocated douars are excluded from time aggregates and never treated as
  `0 min`.
- The LLM is scope-filtered; off-topic questions get a deterministic refusal.
  LLM answers that admit the context is insufficient are replaced by a standard
  refusal (SSE `replace`).
- There is **no authentication or rate limiting**. Run on localhost or a trusted
  network until an auth layer is added.
- Request bodies are not logged by the service; Uvicorn access logs show only
  method/path/status.

---

## 11. Deployment notes

- The RAG service is currently a standalone Uvicorn app; it is **not** part of
  the Docker Compose stack used by the main API on `8000`.
- It can run alongside the main API and shares only the PostGIS database.
- For a production deployment, add authentication, rate limiting, TLS, a
  process supervisor and centralized logs.
- The service has no persistent state, so a restart is safe; only short-term
  sessions are lost.
