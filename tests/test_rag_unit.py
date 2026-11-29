from api.rag.entities import Entity, normalize
from api.rag.intent import parse_budget, parse_threshold, route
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


def test_questions_are_present():
    assert len(QUESTIONS) == 21
    assert all({"id", "question", "intent", "check"} <= set(q) for q in QUESTIONS)
