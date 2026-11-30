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


def test_rag_reload_endpoint():
    health = _health()
    if health["database"].get("status") != "ok":
        pytest.skip("PostGIS not available")
    response = client.post("/api/v1/rag/reload")
    assert response.status_code == 200
    data = response.json()
    assert data["reloaded"] is True
    assert data["entities"]["douar"] == 3017
    assert data["scope"]["douars"] == 792


def test_rag_health_alias_and_session_id_validation():
    alias = client.get("/api/v1/rag/health")
    assert alias.status_code == 200
    assert alias.json()["port"]

    bad = client.post(
        "/api/v1/chat",
        json={"message": "Combien de douars ?", "session_id": "../etc/passwd"},
    )
    assert bad.status_code == 422


def test_commune_ranking_by_eari_orders_descending_most_isolated_first():
    data = _chat("Quelles sont les 5 communes les plus isolées par EARI ?")
    assert data["tool_calls"] == ["ranking_communes"]
    rows = data["facts"]["rows"]
    earis = [float(r["mean_eari"]) for r in rows]
    assert earis == sorted(earis, reverse=True)
    assert rows[0]["commune_name_fr"] == "Tassift"


def test_commune_scoped_douar_and_facility_counts():
    tassift = _chat("Combien de douars compte la commune de Tassift ?")
    assert tassift["tool_calls"] == ["count_douars"]
    assert tassift["facts"]["douars"] == 20
    assert tassift["facts"]["unlocated"] == 5

    amtar_unloc = _chat("Combien de douars sont non localisés à Amtar ?")
    assert amtar_unloc["tool_calls"] == ["count_douars"]
    assert amtar_unloc["facts"]["unlocated"] == 10

    bab_berred_fac = _chat("Combien de centres de santé à Bab Berred ?")
    assert bab_berred_fac["tool_calls"] == ["count_facilities"]
    assert "Bab Berred" in bab_berred_fac["answer"]
    assert bab_berred_fac["facts"]["commune_count"] >= 1


def test_population_time_threshold_with_punctuation_uses_coverage():
    data = _chat("Combien de personnes à moins de 60 min?")
    assert data["tool_calls"] == ["aggregate_coverage"]
    assert "225 297" in data["answer"]


def test_scenario_discloses_budget_adjustment_and_clarifies_duplicate_douar():
    adj = _chat("Quel est le plan 20M/60 équilibré ?")
    assert adj["tool_calls"] == ["scenario_lookup"]
    assert adj["facts"].get("adjusted_from", {}).get("budget") == 20_000_000
    assert "ajusté" in adj["answer"].lower()

    dup = _chat("Profil du douar أزغار")
    assert dup["tool_calls"] == ["clarify_douar"]
    assert len(dup["facts"]["ambiguous_douars"]) > 1


def test_chefchaouen_pilot_queries_not_filtered_to_urban_commune():
    ranked = _chat("Quels sont les 5 douars les plus isolés de Chefchaouen ?")
    assert ranked["tool_calls"] == ["ranking_douars"]
    assert len(ranked["facts"]["rows"]) == 5

    cov = _chat("Combien de personnes sont au-delà de 60 min à Chefchaouen ?")
    assert cov["tool_calls"] == ["aggregate_coverage"]
    assert "38 534" in cov["answer"]


def test_clarify_douar_prefers_pilot_over_non_pilot_ties():
    dup = _chat("Profil du douar أزغار")
    assert dup["tool_calls"] == ["clarify_douar"]
    assert "(hors pilote)" not in dup["answer"]
    assert any(code.startswith("151") for code in dup["facts"]["ambiguous_douars"])


def test_tth_regional_counts_and_non_pilot_m1_profile():
    douars = _chat("Combien de douars compte toute la région TTH ?")
    assert douars["tool_calls"] == ["count_douars"]
    assert douars["facts"].get("scope") == "tth"
    assert "3 017" in douars["answer"]

    communes = _chat("Combien de communes compte toute la région TTH ?")
    assert communes["tool_calls"] == ["count_communes"]
    assert communes["facts"].get("scope") == "tth"
    assert "146" in communes["answer"]

    row = db.fetch_one(
        """
        select d.douar_code
        from douars_geolocated d
        join r1_m1_tth t on d.douar_code = t.douar_code
        where d.province_fr != 'Chefchaouen'
          and d.confidence != 'unlocated'
          and t.m1_pred_cv is not null
        limit 1
        """
    )
    if row:
        prof = _chat(f"Donne-moi le profil du douar {row['douar_code']}")
        assert prof["tool_calls"] == ["village_profile"]
        assert prof["facts"].get("outside_pilot") is True
        assert prof["facts"].get("m1_pred_cv") is not None
        assert "M1 régional" in prof["answer"]


def test_metrics_includes_m1_regional_and_m2_school():
    m = _chat("Quelle est la performance de M1 et M2 ?")
    assert m["tool_calls"] == ["model_metrics"]
    assert "21,1" in m["answer"]
    assert "0,035" in m["answer"]
    assert "0,945" in m["answer"]
    assert "0,929" in m["answer"]
