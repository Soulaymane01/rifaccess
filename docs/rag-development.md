# RAG development guide

**Audience:** developers extending the backend RAG service.
**Service version:** `0.2.0`

> Related docs: [overview](rag-backend.md) · [API](rag-api.md) ·
> [operations](rag-operations.md) · [evaluation](rag-evaluation.md) ·
> [data contract](rag-data-contract.md)

---

## 1. Code map

```
api/
  rag_main.py              FastAPI app, CORS, /docs, root redirect
  rag/
    config.py              env vars, service thresholds, scenario config
    db.py                  read-only SQLAlchemy engine, health, fetch helpers
    entities.py            name normalization and entity index
    knowledge.py           curated chunks + hybrid TF-IDF/lexical retrieval
    intent.py              deterministic French/English intent router
    tools.py               parameterized SQL tools, ToolResult, French templates
    llm.py                 Ollama generate/stream + refusal detection
    service.py             route → tool → answer; JSON and SSE orchestration
    suggestions.py         deterministic follow-up suggestions
    router.py              HTTP routes
    schemas.py             Pydantic request/response contracts
    questions.py           32-question evaluation set with tools/mode
scripts/
  eval_rag.py              live HTTP evaluation runner
tests/
  test_rag_unit.py         routing/parsers/refusal tests, no DB
  test_rag_api.py          DB-backed API, SSE, sessions, comparisons
```

---

## 2. Request flow

```
message
  ↓
entities.get_index().find(message)       # douars, communes, facilities
  ↓
intent.route(message, entities, history) # deterministic rules
  ↓
tools.dispatch(intent)                   # fixed, parameterized SQL or curated chunks
  ↓
ToolResult(answer, facts, sources, tool_calls, map_focus, mode)
  ↓
if mode == "context" and intent is general/general_fallback:
    llm.generate / llm.stream             # explanation only
  ↓
service._response / SSE done             # sources, facts, map_focus, suggestions
```

### JSON path

`service.answer()` calls `_prepare()`, optionally calls the LLM, then
`_response()` and returns a `ChatResponse`.

### SSE path

`service.stream_answer()` yields:

1. `meta` — session, sources, facts, map focus, suggestions, intended mode.
2. `token` — one or many chunks.
3. `replace` — optional authoritative replacement (LLM refusal/failure).
4. `done` — full `ChatResponse`; authoritative.
5. `error` — data failure before an answer.

`done` is what clients should persist. Tokens are provisional.

---

## 2.1 Tool catalogue

| Tool call | Intent family | Purpose | Source |
|---|---|---|---|
| `count_douars` | aggregate | 792 / 580 / 212 counts | `r1_villages` |
| `count_communes` | aggregate | 27 pilot communes | `r1_communes` / scope |
| `count_facilities` | aggregate | TTH/province/pilot facility counts | `facilities_tth` |
| `aggregate_population` | aggregate | total/located/unlocated population | `r1_villages` |
| `aggregate_coverage` | aggregate | people/time beyond a threshold, coverage % | `r1_villages` |
| `aggregate_by_confidence` | aggregate | counts by high/medium/unlocated | `r1_villages` |
| `ranking_douars` | ranking | top N by EARI/time, with drivers | `r1_villages` |
| `ranking_communes` | ranking | top N by EARI mean/priority | `r1_communes` |
| `village_profile` | profile | douar profile + map focus | `r1_villages` |
| `commune_profile` | profile | commune profile + top douars | `r1_communes` / `r1_villages` |
| `commune_profile_outside_pilot` | profile | explicit outside-pilot answer | `tth_communes` |
| `facility_profile` | profile | facility name/type/commune | `facilities_tth` |
| `compare_entities` | compare | two douars or two communes side by side | `r1_villages` / `r1_communes` |
| `scenario_lookup` | scenario | precomputed health/school plan(s), sites and constraints | `r2_*` / `school_*` |
| `scenario_options` | scenario | available budgets/thresholds | config |
| `model_metrics` | metrics | M1/M2 scores | manifest/metrics files |
| `knowledge_search` | definition/general | curated chunks (hybrid retrieval) | `knowledge.KNOWLEDGE` |
| `constraint_lookup` | constraints | site constraint flags summary | `r2_sites` |
| `data_policy` | data_policy | HCP/raw-data refusal | policy |
| `validation_limits` | limits | desk-only validation refusal | knowledge `limits` |
| `off_topic_refusal` | off_topic | out-of-scope refusal | service guard |
| `help` | help | capabilities card | static |
| `llm_fallback` | general | compact base context for the LLM | knowledge `base_context()` |
| `clarify_commune` | profile | ambiguous commune disambiguation | entity index |

Tools return a `ToolResult`; see section 5. The tool name is stable and is used
by the evaluation to prove the answer came from the right path.

---

## 3. Router precedence

`intent.route()` is deliberately ordered. A change to the order can silently
break a family. Current order:

1. **Data policy** — raw HCP/export requests.
2. **Off-topic** — weather/news/jokes etc.
3. **Validation** — “validated in the field?” → desk-only limits answer.
4. **Conversational greeting** — “comment vas-tu”, “how are you”.
5. **Comparison** — two communes or two douars + compare/difference/versus.
6. **Metrics** — M1/M2/MAE/AUC etc., unless a scenario is also mentioned.
7. **Scenario** — plan/budget/million/equity/objective.
8. **Ranking** — top/classement/most isolated/priority.
9. **General** — open-ended project explanation, only if no entities and no
   specific concept term (`eari`, `rai`, `abi`, `m1`, `contrainte`, `plan`, …).
10. **Definition** — no entities, or entities + concept terms.
11. **Constraints** — flood/protected/forest/river/eligible.
12. **Aggregate** — counts, population, coverage, “how many”.
13. **Scenario follow-up fallback** — short “et …” after a scenario.
14. **Profile** — a resolved douar/commune/facility.
15. **Help** — greetings/capability questions or very short messages.
16. **Unknown** — service applies the scope guard and optional LLM fallback.

### Scope guard

`intent.looks_in_scope()` decides whether an unknown/general question is about
RifAccess. Out-of-scope questions become `off_topic` and never reach the LLM.
Keep this list narrow; adding broad words such as `time` or `capital` lets
general-knowledge questions through.

### Concept guard

`intent._has_concept()` prevents broad English/French “what is / explain”
triggers from swallowing deterministic concepts. Add a term here when a new
concept must stay on its dedicated tool.

---

## 4. Adding an intent

1. Add trigger phrases to `ACTION_WORDS` in `api/rag/intent.py`.
2. Add a branch in `route()` at the correct precedence.
3. Add a `ToolResult`-returning function in `api/rag/tools.py`.
4. Register it in `tools.dispatch()`.
5. Add suggestions in `api/rag/suggestions.py`.
6. Add unit tests for routing and API tests for the answer.
7. Add an evaluation question and expected tool/mode.
8. Update these docs and the API reference if the contract changes.

### Example skeleton

```python
# intent.py
ACTION_WORDS["my_family"] = ("my phrase", "another phrase")

# inside route(), before the generic branches
if _has(text, "my_family"):
    return Intent("my_family", params, entities, original, "high")
```

```python
# tools.py
def my_family(intent: Intent) -> ToolResult:
    row = db.fetch_one(
        "select count(*) as n from r1_villages where population > :min",
        {"min": 1000},
    ) or {}
    return ToolResult(
        answer=f"Il y a **{_fmt(row.get('n'))}** douars.",
        facts=row,
        sources=[{"type": "postgis", "name": "r1_villages"}],
        tool_calls=["my_family"],
    )

# dispatch
if intent.name == "my_family":
    return my_family(intent)
```

Never interpolate user text into SQL. Fixed column names may be selected from a
whitelist (as `ranking()` does), but values must be bound parameters.

---

## 5. Adding a SQL tool

### `ToolResult` contract

| Field | Required | Purpose |
|---|---|---|
| `answer` | yes | Markdown answer; numbers formatted for French |
| `facts` | no | Structured data for UI/debugging; must be JSON-serializable or use `default=str` |
| `sources` | no | `{"type", "name", "filter"}` evidence |
| `tool_calls` | no | Stable tool identifiers, used by evaluation |
| `map_focus` | no | `douar_codes`, `commune_codes`, `facility_ids`, `site_ids`, `bbox` |
| `mode` | no | `deterministic` (default) or `context` |

### Rules

- Use `db.fetch_all` / `db.fetch_one` only.
- All dates/datetimes can appear in `facts`; SSE/JSON serialization uses
  `default=str`.
- Include a table/filter in `sources`.
- Include `lat`/`lon`/`commune_code`/`douar_code` rows if you want map focus.
- Format numbers with `_fmt`, `_pct`, `_min`, `_mad`.
- Preserve the **unlocated** rule: never treat null times as 0, never invent
  coordinates.
- Do not add a tool that writes to the database.

---

## 6. Adding knowledge

`api/rag/knowledge.py` contains curated chunks:

```python
{
    "id": "my_topic",
    "title": "My topic",
    "keywords": "term1 term2 synonym",
    "text": "Curated explanation ...",
    "source": "docs/... or table",
}
```

Guidelines:

- Curated only; do not ingest raw developer docs wholesale.
- Do not put volatile numbers in `text` unless they are refreshed from the
  manifest/metrics at import. Numeric answers must come from `tools.py`.
- Add domain synonyms to `keywords`; the TF-IDF index uses title + keywords +
  text.
- If the chunk is needed by the open-ended fallback, add its `id` to
  `base_context()`.
- Restart the service after editing knowledge; the TF-IDF matrix is built lazily
  once per process.

### Hybrid retrieval

`knowledge.search()` blends:

- TF-IDF cosine similarity over word + bigram features;
- title hits (weight 4.0);
- keyword hits (weight 2.0);
- body hits (weight 0.5).

The lexical score remains dominant so exact terms such as `EARI` or `D-027`
outrank paraphrases.

---

## 7. Entity resolution

`api/rag/entities.py` loads:

- 3,017 douars from `douars_geolocated`;
- 146 communes from `tth_communes`;
- 1,502 facilities from `facilities_tth`.

Normalization:

- accents removed, Arabic diacritics removed;
- `Beni`/`Bni` unified;
- `Aït`/`Ait` unified;
- filler words removed for name matching;
- exact 7–13 digit codes short-circuit the fuzzy search.

Facilities are only matched when a facility word is present (`école`,
`collège`, `centre`, `hôpital`, etc.); generic names such as `Ecole` are
penalized so they do not capture “results for schools”. Ambiguous communes
return a clarification instead of an arbitrary profile.

---

## 8. Sessions and suggestions

- `service._history()` / `_remember()` keep the last 5 turns per session.
- TTL and cap are configurable (`RAG_SESSION_TTL_S`, `RAG_MAX_SESSIONS`).
- `reset_session()` is exposed through `DELETE /api/v1/rag/sessions/{id}`.
- Sessions are in-memory; a restart clears them.
- `suggestions.suggestions_for()` returns up to 3 deterministic, answerable
  follow-ups per intent. Keep suggestions within the supported tool set.

---

## 9. LLM layer

- `llm.generate()` — non-streaming Ollama `/api/chat`.
- `llm.stream()` — token stream from Ollama.
- `llm.is_refusal()` — detects an answer that admits the context is
  insufficient.
- The system prompt forbids external knowledge, calculations and invented
  names/numbers.
- `service.answer()`/`stream_answer()` replace refusal-like output with the
  standard refusal.
- The model is never given a database cursor or free SQL.
- Runtime limits: user message <= 1,000 chars; LLM context truncated to 9,000
  chars; `num_ctx=4096`; `num_predict=320`; temperature `0.1`;
  `keep_alive=15m`; request timeout `RAG_LLM_TIMEOUT_S` (default 120 s).

When changing the prompt, re-run the LLM evaluation question (`q28`) and a
manual off-topic check. Do not weaken the refusal rule.

---

## 10. Testing

```bash
make test
.venv/bin/python scripts/eval_rag.py --url http://localhost:8002
```

Test layers:

| File | Requires | Covers |
|---|---|---|
| `tests/test_rag_unit.py` | no DB | normalization, parsers, routing, refusal detection, eval-set size |
| `tests/test_rag_api.py` | PostGIS; Ollama for the LLM stream test | health, chat, profiles, counts, scenarios, SSE, sessions, comparison, suggestions |
| `scripts/eval_rag.py` | running service + PostGIS + Ollama for q28 | 32 live questions, answer fact + tool + mode |

When adding a new failure mode, add a test that fails before the fix.

---

## 11. Versioning and changelog

| Version | Scope |
|---|---|
| `0.1.0` | One-night MVP: deterministic tools, entity index, curated knowledge, Ollama explanation, JSON API |
| `0.2.0` | Phase 2: SSE streaming, suggestions, session TTL/reset, comparisons, ranking drivers, hybrid TF-IDF retrieval, stricter eval, English routing |

Keep `api/rag_main.py` `version=`, `docs/rag-api.md` and this table in sync for
contract changes.
