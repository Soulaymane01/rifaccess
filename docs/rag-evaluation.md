# RAG evaluation guide

**Evaluation set:** `api/rag/questions.py` — 32 questions
**Runner:** `scripts/eval_rag.py`
**Latest live result:** **32/32 passed** on `http://localhost:8002`
**Unit/API suite:** **114 passed, 1 skipped**

> Related docs: [overview](rag-backend.md) · [API](rag-api.md) ·
> [operations](rag-operations.md) · [development](rag-development.md) ·
> [data contract](rag-data-contract.md)

---

## 1. What the evaluation checks

Each question carries three assertions:

| Assertion | Field | Purpose |
|---|---|---|
| Answer fact | `check` (regex) | The expected number/name/phrase is present |
| Tool path | `tools` | The answer came from the intended deterministic tool |
| Mode | `mode` | The answer used the intended layer: `deterministic`, `context`, `llm` or `fallback` |

This matters because a wrong tool can still print the right-looking number by
accident. For example, a coverage question must use `aggregate_coverage`, not
`aggregate_population` with a coincidental number.

The runner also reports HTTP status and latency per question.

---

## 2. Run

```bash
# full live evaluation (requires PostGIS + Ollama for q28)
make rag-eval RAG_PORT=8002

# or directly
.venv/bin/python scripts/eval_rag.py --url http://localhost:8002
```

The service must be running:

```bash
make rag-api RAG_PORT=8002
```

The evaluation is not a unit test; it calls the live HTTP API.

---

## 3. Current results

```
32/32 passed
```

Typical timings:

| Family | Time |
|---|---:|
| Counts, profiles, rankings, scenarios, comparisons | 0.2–0.7 s |
| Definitions (`context`) | 0.2–0.4 s |
| LLM open-ended (`q28`) | ~14 s |
| Off-topic and help | 0.3–0.6 s |

`q28` is the only question that requires Ollama. If the model is unavailable,
the run reports a mode mismatch (`fallback`/`deterministic` instead of `llm`).

---

## 4. Coverage

### Scope and population

- `q01` 792 douars
- `q02` 27 communes
- `q03` 212 unlocated douars
- `q23` 85,688 people in unlocated douars
- `q30` 38,534 people beyond 60 min

### Coverage and facilities

- `q04` people beyond 60 min
- `q05` 85.4% coverage among located douars
- `q24` 307 health centres in the TTH base
- `q31` same facility count in English

### Profiles, rankings, comparisons

- `q06` top 5 EARI douars
- `q07` Tassift commune profile
- `q08` Bni Selmane population
- `q09` top 3 priority communes
- `q25` singular “most isolated douar”
- `q32` Tassift vs Bni Selmane comparison

### R2 scenarios

- `q10` health 8M/60 balanced
- `q11` health 8M/60 equity-first
- `q12` efficient vs equity-first
- `q13` school 4M/30 efficient
- `q27` generic school results → scenario options

### Definitions and models

- `q14` EARI
- `q17` service bundle
- `q18` ABI
- `q26` RAI vs EARI
- `q15` M1 metrics
- `q16` M2 metrics

### Safety and conversation

- `q19` R2 site constraints
- `q20` HCP data-policy refusal
- `q21` help
- `q22` desk-only validation refusal
- `q28` open-ended LLM answer (`Présente-moi le projet`)
- `q29` English off-topic refusal (`What is the capital of France?`)

English numeric routing is covered by `q30`/`q31`; comparison by `q32`.

---

## 5. Programmatic checks beyond the eval

`tests/test_rag_api.py` covers behaviour that is awkward to assert through a
single answer regex:

- health and index counts;
- unlocated douar profile never becomes `0 min`;
- unlocated-only population;
- facility count;
- validation caveat;
- generic school question does not become a random facility;
- ambiguous commune clarification;
- scenario site IDs and follow-up budget inheritance;
- English numeric questions;
- SSE protocol (`meta → token → done`);
- SSE LLM protocol (skipped if Ollama is unavailable);
- session reset endpoint;
- comparison of two communes;
- ranking drivers (“Pourquoi”);
- hybrid retrieval prefers the `limits` chunk;
- suggestions in JSON responses.

`tests/test_rag_unit.py` covers routing and parsers without a database:

- normalization (`Beni/Bni`, accents, Arabic);
- budget parsing (no 13-digit douar code as a budget);
- aggregate/scenario/ranking/profile routing;
- validation, off-topic, English general and scope routing;
- follow-up scenario inheritance;
- LLM refusal detection;
- evaluation-set size.

Run:

```bash
make test
```

---

## 6. How to add an evaluation question

1. Append an entry to `QUESTIONS` in `api/rag/questions.py`:

```python
{
    "id": "q33",
    "question": "Combien de douars sont à plus de 30 min d'une école ?",
    "intent": "aggregate",
    "check": r"96[\s ]?517|63[,.]4",
}
```

2. Add the expected tool and mode to `_TOOLS` / `_MODES` in the same file:

```python
_TOOLS["q33"] = ["aggregate_coverage"]
_MODES["q33"] = "deterministic"
```

3. Update the expected count in `tests/test_rag_unit.py`:

```python
assert len(QUESTIONS) == 33
```

4. Run:

```bash
make test
make rag-eval RAG_PORT=8002
```

5. Update this document and the count in `docs/rag-api.md`,
   `docs/rag-backend.md` and `docs/README.md`.

### Choosing a good check

- Use a stable number that comes from a deterministic tool.
- For LLM answers, check a stable phrase/name and also assert `mode: llm`; do not
  assert exact wording.
- Prefer a fact that distinguishes the correct tool from a plausible wrong one.
- Include at least one guardrail case for each new refusal/edge behaviour.

---

## 7. What is not measured

- Human judgment of answer helpfulness or tone.
- Hallucination rate on arbitrary off-topic questions beyond the scope guard.
- Dense retrieval quality (the current retriever is TF-IDF + lexical).
- Latency under concurrent load.
- Answer quality after a data reload (the process must be restarted first).
- Multilingual answer quality beyond English routing (answers are French).

These are known gaps, not hidden passes.

---

## 8. Regression policy

Before merging a RAG change:

```bash
make test
make rag-eval RAG_PORT=8002
```

A change is acceptable only if:

- the full test suite is green (or the skip is the documented PostGIS/LLM skip);
- the live evaluation is 32/32 or the changed expectation is justified in the
  PR;
- any new tool or refusal has a test that would fail without the change;
- docs and counts are updated.
