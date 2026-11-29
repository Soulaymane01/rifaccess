from api.rag.entities import Entity, normalize
from api.rag.intent import looks_in_scope, parse_budget, parse_threshold, route
from api.rag.llm import is_refusal
from api.rag.questions import QUESTIONS


def test_normalize_beni_and_accents():
    assert normalize("Beni Selmane") == normalize("Bni Selmane")
    assert normalize("École primaire") == "ecole primaire"
    assert normalize("أدار") == normalize("أدار")


def test_budget_parser_does_not_treat_douar_code_as_budget():
    assert parse_budget("plan 8M/60") == 8_000_000
    assert parse_budget("8 millions de MAD") == 8_000_000
    assert parse_budget("profil du douar 1510303202001") is None
    assert parse_threshold("seuil de 30 min", "school") == 30


def test_router_aggregate_and_scenario():
    assert route("Combien de personnes sont au-delà de 60 min ?", []).name == "aggregate"
    scenario = route("Quel est le plan 8M/60 équilibré ?", [])
    assert scenario.name == "scenario"
    assert scenario.params["budget"] == 8_000_000
    assert scenario.params["threshold"] == 60
    assert scenario.params["objective"] == "balanced"


def test_router_ranking_before_definition():
    intent = route("Quels sont les 5 douars les plus isolés selon l'EARI ?", [])
    assert intent.name == "ranking"
    assert intent.params["metric"] == "eari"


def test_router_profile_with_entity():
    tassift = Entity(kind="commune", code="11510711", name="Tassift", province="Chefchaouen")
    intent = route("Donne-moi le profil de Tassift", [tassift])
    assert intent.name == "profile"
    assert intent.entity is not None
    assert intent.entity.kind == "commune"


def test_router_constraints_not_definition():
    # "contraintes" contains the substring "rai"; word-boundary matching must
    # not route it to a definition.
    assert route("Quelles contraintes ont les sites R2 ?", []).name == "constraints"


def test_router_validation_before_scenario():
    intent = route("Le plan 8M/60 est-il validé sur le terrain ?", [])
    assert intent.name == "limits"


def test_router_singular_ranking():
    intent = route("Quel est le douar le plus isolé ?", [])
    assert intent.name == "ranking"
    assert intent.params["metric"] == "eari"
    assert intent.params["top_n"] == 1


def test_router_follow_up_scenario_inherits_budget():
    history = [{
        "intent": "scenario",
        "params": {"service": "health", "budget": 8_000_000, "threshold": 60,
                   "objective": "balanced"},
        "entity": None,
    }]
    intent = route("Et en équité d'abord ?", [], history)
    assert intent.name == "scenario"
    assert intent.params["service"] == "health"
    assert intent.params["budget"] == 8_000_000
    assert intent.params["threshold"] == 60
    assert intent.params["objective"] == "equity_first"


def test_router_off_topic():
    assert route("Quel temps fera-t-il demain à Chefchaouen ?", []).name == "off_topic"
    # An access-time question must not be mistaken for weather.
    assert route("Quel temps d'accès pour un centre de santé ?", []).name == "aggregate"


def test_general_english_questions_reach_the_llm_layer():
    assert route("How does it work?", []).name == "general"
    assert route("What is RifAccess?", []).name == "general"
    assert route("Présente-moi le projet", []).name == "general"
    # Specific concepts must stay on their deterministic tools.
    assert route("What is EARI?", []).name == "definition"
    assert route("Qu'est-ce que le service bundle ?", []).name == "definition"


def test_english_numeric_and_scenario_routing():
    assert route("How many people are beyond 60 min?", []).name == "aggregate"
    assert route("How many health centres are in the database?", []).name == "aggregate"
    assert route("What are the 5 most isolated douars?", []).name == "ranking"
    assert route("What is the 8M/60 balanced health plan?", []).name == "scenario"
    assert route("Is the 8M/60 plan validated in the field?", []).name == "limits"


def test_scope_filter_blocks_non_project_questions():
    assert looks_in_scope("What is RifAccess?")
    assert looks_in_scope("How does it work?")
    assert not looks_in_scope("What is the capital of France?")
    assert not looks_in_scope("Who won the World Cup?")


def test_llm_refusal_detection():
    assert is_refusal("La question ne concerne pas le contexte fourni. Paris.")
    assert not is_refusal("RifAccess est un outil d'aide à la décision.")


def test_questions_are_present():
    assert len(QUESTIONS) == 32
    assert all({"id", "question", "intent", "check"} <= set(q) for q in QUESTIONS)


def test_sql_identifier_allowlist_blocks_injection():
    import pytest

    from api.rag.tools import _ALLOWED_PLAN_TABLES, _require_identifier

    assert _require_identifier("r2_plans", _ALLOWED_PLAN_TABLES, "plan table") == "r2_plans"
    with pytest.raises(ValueError, match="Invalid plan table"):
        _require_identifier("r2_plans; drop table r1_villages", _ALLOWED_PLAN_TABLES, "plan table")


def test_scope_cache_retries_after_db_failure(monkeypatch):
    from api.rag import knowledge

    calls = 0

    def fake_fetch():
        nonlocal calls
        calls += 1
        if calls == 1:
            return dict(knowledge._FALLBACK_SCOPE), False
        live = dict(knowledge._FALLBACK_SCOPE)
        live["douars"] = 999
        return live, True

    monkeypatch.setattr(knowledge, "_fetch_scope_from_db", fake_fetch)
    monkeypatch.setattr(knowledge, "_SCOPE_CACHE", None)
    monkeypatch.setattr(knowledge, "_SCOPE_IS_LIVE", False)

    first = knowledge.get_scope()
    assert first["douars"] == 792
    # Prior attempt fell back, so the next call must retry DB instead of serving stale fallback.
    second = knowledge.get_scope()
    assert second["douars"] == 999
    # Cached live value is reused without hitting DB again until TTL/force.
    third = knowledge.get_scope()
    assert third["douars"] == 999
    assert calls == 2


def test_standalone_question_does_not_inherit_prior_service():
    history = [{
        "intent": "scenario",
        "params": {"service": "school", "budget": 4_000_000, "threshold": 30, "objective": "efficient"},
        "entity": {"kind": "commune", "code": "11510711", "name": "Tassift", "pilot": True},
    }]
    standalone = route("Combien de personnes sont au-delà de 60 min ?", [], history)
    assert standalone.name == "aggregate"
    assert standalone.params["service"] == "health"
    assert standalone.params["budget"] is None
    assert standalone.entity is None

    follow_up = route("Et pour ce douar ?", [], history)
    assert follow_up.entity is not None
    assert follow_up.entity.code == "11510711"


def test_follow_up_can_switch_from_school_back_to_health():
    history = [{
        "intent": "scenario",
        "params": {"service": "school", "budget": 4_000_000, "threshold": 30, "objective": "efficient"},
        "entity": None,
    }]
    switched = route("Et pour la santé ?", [], history)
    assert switched.name == "scenario"
    assert switched.params["service"] == "health"
    assert switched.params["budget"] is None
    assert switched.params["threshold"] == 60


def test_conf_drops_legacy_low_tier_and_session_memory_is_json_safe():
    import json

    from api.rag import service
    from api.rag.tools import _conf

    assert _conf("high") == "haute"
    assert _conf("unlocated") == "non localisée"
    assert _conf("low") != "faible"
    assert "inconnue" in _conf("low")

    tassift = Entity(kind="commune", code="11510711", name="Tassift", province="Chefchaouen")
    intent = route("Donne-moi le profil de Tassift", [tassift])
    service._remember("unit-json-test", "Donne-moi le profil de Tassift", intent, tassift)
    try:
        serialized = json.dumps(service._history("unit-json-test"))
        assert "11510711" in serialized
    finally:
        service.reset_session("unit-json-test")
