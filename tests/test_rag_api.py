import json

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("sqlalchemy")
pytest.importorskip("psycopg")

from fastapi.testclient import TestClient  # noqa: E402

from api.rag import db, knowledge  # noqa: E402
from api.rag_main import app  # noqa: E402

client = TestClient(app)


def _health():
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    return response.json()


def test_health_and_index():
    health = _health()
    if health["database"].get("status") != "ok" or not health["index"].get("loaded"):
        pytest.skip("PostGIS/RAG index not available")
    assert health["database"]["tables"]["r1_villages"] == 792
    assert health["index"]["entities"]["douar"] == 3017


def test_chat_count_question():
    health = _health()
    if health["database"].get("status") != "ok":
        pytest.skip("PostGIS not available")
    response = client.post(
        "/api/v1/chat",
        json={"message": "Combien de douars compte le pilote de Chefchaouen ?"},
    )
    assert response.status_code == 200
    data = response.json()
    assert "792" in data["answer"]
    assert "580" in data["answer"]
    assert data["session_id"]


def test_unlocated_douar_never_becomes_zero():
    health = _health()
    if health["database"].get("status") != "ok":
        pytest.skip("PostGIS not available")
    row = db.fetch_one(
        "select douar_code from r1_villages where geolocation_confidence = 'unlocated' limit 1"
    )
    if not row:
        pytest.skip("No unlocated douar in this dataset")
    response = client.post(
        "/api/v1/chat",
        json={"message": f"Donne-moi le profil du douar {row['douar_code']}"},
    )
    assert response.status_code == 200
    data = response.json()
    assert "non localisé" in data["answer"].lower() or "non localisee" in data["answer"].lower()
    assert data["map_focus"] is None
    assert data["facts"].get("unlocated") is True


def _chat(message: str, session_id: str | None = None):
    health = _health()
    if health["database"].get("status") != "ok":
        pytest.skip("PostGIS not available")
    payload = {"message": message}
    if session_id:
        payload["session_id"] = session_id
    response = client.post("/api/v1/chat", json=payload)
    assert response.status_code == 200
    return response.json()


def test_unlocated_population_is_not_the_total_population():
    data = _chat("Combien de personnes vivent dans les douars non localisés ?")
    assert "85 688" in data["answer"]
    assert "349 519" not in data["answer"]
    assert data["facts"]["population_filter"] == "unlocated"


def test_facility_count_question():
    data = _chat("Combien de centres de santé y a-t-il dans la base ?")
    assert data["tool_calls"] == ["count_facilities"]
    assert "307" in data["answer"]


def test_validation_question_keeps_desk_caveat():
    data = _chat("Le plan 8M/60 est-il validé sur le terrain ?")
    assert data["tool_calls"] == ["validation_limits"]
    assert "desk" in data["answer"]
    assert "pas une recommandation de construction" in data["answer"]


def test_generic_school_question_is_not_a_facility_profile():
    data = _chat("Quels sont les résultats pour les écoles ?")
    assert data["tool_calls"] == ["scenario_options"]
    assert "2 000 000" in data["answer"]


def test_ambiguous_commune_asks_for_precision():
    data = _chat("Parle-moi de Bni Ahmed")
    assert "Bni Ahmed Cherqia" in data["answer"]
    assert "Bni Ahmed Gharbia" in data["answer"]
    assert data["tool_calls"] == ["clarify_commune"]


def test_english_numeric_questions_use_the_same_tools():
    population = _chat("How many people live in unlocated douars?")
    assert population["tool_calls"] == ["aggregate_population"]
    assert "85 688" in population["answer"]

    facilities = _chat("How many health centres are in the database?")
    assert facilities["tool_calls"] == ["count_facilities"]
    assert "307" in facilities["answer"]


def test_scenario_returns_site_ids_and_follow_up_keeps_budget():
    first = _chat("Quel est le plan 8M/60 équilibré pour la santé ?")
    assert first["map_focus"]["site_ids"]
    assert "M2-" in first["answer"]

    follow_up = _chat("Et en équité d'abord ?", first["session_id"])
    assert follow_up["facts"]["plans"][0]["objective"] == "equity_first"
    assert "8 000 000" in follow_up["answer"]


def _stream_events(message: str):
    with client.stream(
        "POST", "/api/v1/chat/stream", json={"message": message}
    ) as response:
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/event-stream")
        event = None
        events = []
        for line in response.iter_lines():
            if line.startswith("event: "):
                event = line[7:]
            elif line.startswith("data: "):
                events.append((event, json.loads(line[6:])))
        return events


def test_stream_deterministic_protocol():
    events = _stream_events("Combien de douars compte le pilote ?")
    names = [name for name, _ in events]
    assert names[:2] == ["meta", "token"]
    assert names[-1] == "done"
    assert "792" in events[-1][1]["answer"]
    assert events[0][1]["tool_calls"] == ["count_douars"]
    assert events[0][1]["suggestions"]


def test_session_reset_endpoint():
    data = _chat("Combien de douars compte le pilote ?")
    session_id = data["session_id"]
    first = client.delete(f"/api/v1/rag/sessions/{session_id}")
    assert first.status_code == 200
    assert first.json()["deleted"] is True
    second = client.delete(f"/api/v1/rag/sessions/{session_id}")
    assert second.json()["deleted"] is False


def test_compare_two_communes():
    data = _chat("Compare Tassift et Bni Selmane")
    assert data["tool_calls"] == ["compare_entities"]
    assert "Tassift" in data["answer"]
    assert "Bni Selmane" in data["answer"]
    assert "Plus isolée" in data["answer"]


def test_ranking_includes_drivers():
    data = _chat("Quels sont les 5 douars les plus isolés selon l'EARI ?")
    assert "Pourquoi" in data["answer"]
    assert "vulnérabilité" in data["answer"]


def test_hybrid_retrieval_prefers_the_limits_chunk():
    hits = knowledge.search("Quelles sont les limites du système ?", top_k=1)
    assert hits and hits[0]["id"] == "limits"


def test_scenario_response_has_suggestions():
    data = _chat("Quel est le plan 8M/60 équilibré ?")
    assert data["suggestions"]
    assert any("équité" in suggestion for suggestion in data["suggestions"])


def test_stream_llm_protocol():
    health = _health()
    llm_status = health.get("llm") or {}
    if not (llm_status.get("available") and llm_status.get("model_present")):
        pytest.skip("Ollama/model not available")

    events = _stream_events("What is RifAccess?")
    names = [name for name, _ in events]
    assert names[0] == "meta"
    assert "token" in names
    assert names[-1] == "done"
    assert events[0][1]["mode"] == "llm"

    done = events[-1][1]
    assert done["llm_used"] is True
    assert done["mode"] == "llm"
    assert "RifAccess" in done["answer"]
    assert done["suggestions"]
