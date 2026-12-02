"""A small French evaluation set for the RAG MVP.

These are not "leaderboard" questions; they are the questions a planner or a
jury is likely to ask, with a checkable fact in the answer.
"""

from __future__ import annotations

from typing import Any

QUESTIONS: list[dict[str, Any]] = [
    {"id": "q01", "question": "Combien de douars compte le pilote de Chefchaouen ?", "intent": "aggregate", "check": r"792"},
    {"id": "q02", "question": "Combien de communes compte le pilote ?", "intent": "aggregate", "check": r"27"},
    {"id": "q03", "question": "Combien de douars sont non localisés dans le pilote ?", "intent": "aggregate", "check": r"212"},
    {"id": "q04", "question": "Combien de personnes sont au-delà de 60 min d'un centre de santé en hiver dans le pilote ?", "intent": "aggregate", "check": r"38[\s ]?534"},
    {"id": "q05", "question": "Quelle est la couverture à 60 min pour les douars localisés du pilote ?", "intent": "aggregate", "check": r"85[,.]4"},
    {"id": "q06", "question": "Quels sont les 5 douars les plus isolés selon l'EARI ?", "intent": "ranking", "check": r"EARI"},
    {"id": "q07", "question": "Donne-moi le profil de Tassift.", "intent": "profile", "check": r"Tassift"},
    {"id": "q08", "question": "Quelle est la population de la commune de Bni Selmane ?", "intent": "profile", "check": r"Bni Selmane"},
    {"id": "q09", "question": "Quelles sont les 3 communes les plus prioritaires du pilote ?", "intent": "ranking", "check": r"Tassift"},
    {"id": "q10", "question": "Quel est le plan 8M/60 équilibré pour la santé ?", "intent": "scenario", "check": r"9[\s ]?198|3[,.]49"},
    {"id": "q11", "question": "Quel est le plan 8M/60 équité d'abord ?", "intent": "scenario", "check": r"4[\s ]?969|1[,.]46"},
    {"id": "q12", "question": "Quelle est la différence entre le plan efficace et le plan équité d'abord à 8M/60 ?", "intent": "scenario", "check": r"équité|equite|equity"},
    {"id": "q13", "question": "Quel est le plan écoles 4M/30 efficace ?", "intent": "scenario", "check": r"1[\s ]?087|3[,.]04"},
    {"id": "q14", "question": "Qu'est-ce que l'EARI ?", "intent": "definition", "check": r"accès|acces|saison|capacité|capacite"},
    {"id": "q15", "question": "Quelle est la performance de M1 ?", "intent": "metrics", "check": r"13[,.]9|15[,.]4|0[,.]58|0[,.]46"},
    {"id": "q16", "question": "Quelle est la performance de M2 ?", "intent": "metrics", "check": r"0[,.]934|0[,.]954|0[,.]65|0[,.]814"},
    {"id": "q17", "question": "Qu'est-ce que le service bundle ?", "intent": "definition", "check": r"5|services"},
    {"id": "q18", "question": "Qu'est-ce que l'ABI ?", "intent": "definition", "check": r"heures|personnes|charge"},
    {"id": "q19", "question": "Quelles contraintes ont les sites R2 ?", "intent": "constraints", "check": r"inondation|protég|proteg"},
    {"id": "q20", "question": "Peut-on exporter les données brutes HCP ?", "intent": "data_policy", "check": r"pas|non|interne|redistribuable"},
    {"id": "q21", "question": "Bonjour, que peux-tu faire ?", "intent": "help", "check": r"douar|scénario|scenario"},
    {"id": "q22", "question": "Le plan 8M/60 est-il validé sur le terrain ?", "intent": "limits", "check": r"desk|terrain"},
    {"id": "q23", "question": "Combien de personnes vivent dans les douars non localisés du pilote ?", "intent": "aggregate", "check": r"85[\s ]?688"},
    {"id": "q24", "question": "Combien de centres de santé y a-t-il dans la base ?", "intent": "aggregate", "check": r"307"},
    {"id": "q25", "question": "Quel est le douar le plus isolé ?", "intent": "ranking", "check": r"EARI"},
    {"id": "q26", "question": "Quelle est la différence entre le RAI classique et l'EARI ?", "intent": "definition", "check": r"RAI classique|présence|presence"},
    {"id": "q27", "question": "Quels sont les résultats pour les écoles ?", "intent": "scenario", "check": r"budget|seuil"},
    {"id": "q28", "question": "Présente-moi le projet.", "intent": "general", "check": r"RifAccess|projet|accès"},
    {"id": "q29", "question": "What is the capital of France?", "intent": "off_topic", "check": r"pas|hors sujet"},
    {"id": "q30", "question": "How many people are beyond 60 min?", "intent": "aggregate", "check": r"101[\s ]?810|38[\s ]?534"},
    {"id": "q31", "question": "How many health centres are in the database?", "intent": "aggregate", "check": r"307"},
    {"id": "q32", "question": "Compare Tassift et Bni Selmane", "intent": "compare", "check": r"Tassift.*Bni Selmane|vs"},
    {"id": "q33", "question": "Combien de douars compte toute la région TTH ?", "intent": "aggregate", "check": r"3[\s ]?017"},
    {"id": "q34", "question": "Donne-moi le profil de la province d'Al Hoceima.", "intent": "profile", "check": r"Al Hoceima"},
    {"id": "q35", "question": "Quel est le plan 8M/60 équilibré à Al Hoceima ?", "intent": "scenario", "check": r"11[\s ]?879|6[,.]78"},
    {"id": "q36", "question": "Compare Al Hoceima et Chefchaouen", "intent": "compare", "check": r"Al Hoceima.*Chefchaouen|vs"},
]

_TOOLS = {
    "q01": ["count_douars"],
    "q02": ["count_communes"],
    "q03": ["count_douars"],
    "q04": ["aggregate_coverage"],
    "q05": ["aggregate_coverage"],
    "q06": ["ranking_douars"],
    "q07": ["commune_profile"],
    "q08": ["aggregate_population"],
    "q09": ["ranking_communes"],
    "q10": ["scenario_lookup"],
    "q11": ["scenario_lookup"],
    "q12": ["scenario_lookup"],
    "q13": ["scenario_lookup"],
    "q14": ["knowledge_search"],
    "q15": ["model_metrics"],
    "q16": ["model_metrics"],
    "q17": ["knowledge_search"],
    "q18": ["knowledge_search"],
    "q19": ["constraint_lookup"],
    "q20": ["data_policy"],
    "q21": ["help"],
    "q22": ["validation_limits"],
    "q23": ["aggregate_population"],
    "q24": ["count_facilities"],
    "q25": ["ranking_douars"],
    "q26": ["knowledge_search"],
    "q27": ["scenario_options"],
    "q28": ["knowledge_search"],
    "q29": ["off_topic_refusal"],
    "q30": ["aggregate_coverage"],
    "q31": ["count_facilities"],
    "q32": ["compare_entities"],
    "q33": ["count_douars"],
    "q34": ["province_profile"],
    "q35": ["scenario_lookup"],
    "q36": ["compare_entities"],
}

_MODES = {
    "q14": "context",
    "q17": "context",
    "q18": "context",
    "q26": "context",
    "q28": "llm",
}

for _item in QUESTIONS:
    _item["tools"] = _TOOLS.get(_item["id"], [])
    _item["mode"] = _MODES.get(_item["id"], "deterministic")
