"""Deterministic intent routing for the RAG MVP.

The LLM does not choose the data tool. A small rule-based router selects a
parameterized query, which keeps numeric answers exact and auditable. The LLM
is used later only to explain retrieved facts.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from api.rag.entities import Entity
from api.rag.config import SERVICE_THRESHOLDS

ACTION_WORDS = {
    "help": ("bonjour", "salut", "hello", "hi", "hey", "bonsoir", "coucou", "test",
             "aide", "help", "help me", "can you help", "que peux-tu", "comment utiliser",
             "capacités", "what can you do", "how are you", "comment vas tu",
             "good morning", "good evening", "who are you", "qui es tu"),
    "ranking": ("top ", "classement", "plus isoles", "plus isolés", "plus isolees", "plus isolées",
                "plus isole", "plus isolé", "plus isolee", "plus isolée",
                "le plus", "la plus", "les plus", "pires", "meilleurs", "prioritaires", "rang", "classer",
                "most isolated", "most vulnerable", "priority", "priorities", "ranking", "worst", "best"),
    "aggregate": ("combien", "nombre", "population", "personnes", "habitants", "part ", "pourcentage",
                  "au-dela", "au-delà", "plus de", "depasse", "dépasse", "couverture", "couvre",
                  "temps d'acces", "temps d acces", "temps de trajet", "temps de parcours",
                  "how many", "number of", "people", "inhabitants", "beyond", "over",
                  "coverage", "covered", "percentage", "percent"),
    "compare": ("compare", "comparer", "comparaison", "difference", "différence",
                "versus", " vs ", "plus isole que", "plus isolé que", "mieux que"),
    "scenario": ("scenario", "scénario", "plan", "budget", "million", "millions", "m mad", "investir",
                 "equite", "équité", "equity", "efficace", "efficient", "equilibre", "équilibré",
                 "balanced", "objectif", "sites proposes", "schools", "investment",
                 "resultat", "resultats", "résultat", "résultats"),
    "metrics": ("mae", "rmse", "auc", "average precision", "interval", "intervalle", "performance",
                "modele", "model", "modèle", "m1", "m2", "précision", "precision", "accuracy"),
    "definition": ("eori", "eari", "qu'est-ce", "qu est ce", "difference", "différence", "comment",
                   "pourquoi", "methode", "méthode", "signifie", "definition", "définition", "rai",
                   "abi", "service bundle", "indice", "isolement", "limites"),
    "constraints": ("contrainte", "contraintes", "constraint", "constraints",
                    "inondation", "inondations", "flood", "protege", "protégé",
                    "proteges", "protégés", "protected", "foret", "forêt", "forest",
                    "riviere", "rivière", "river", "site candidat", "sites candidats",
                    "eligible", "éligible", "eligibles", "éligibles"),
    "data_policy": ("donnees brutes", "données brutes", "raw data", "export", "excel",
                    "hcp", "data_supp", "licence", "license"),
    "validation": ("valide sur le terrain", "validé sur le terrain", "validation terrain",
                   "validation de terrain", "validation sur le terrain", "field validation",
                   "validated in the field", "is it validated", "est-il valide",
                   "est-elle valide", "recommendation de construction",
                   "recommandation de construction", "construction recommendation",
                   "peut-on construire", "valide-t-on"),
    "off_topic": ("meteo", "météo", "temps fera", "weather", "actualite", "actualités",
                  "news", "football", "match de", "joke", "blague", "recipe", "recette de cuisine"),
    "general": ("comment fonctionne", "comment marche", "a quoi sert", "à quoi sert",
                "presente", "présente", "presenter", "présenter", "presente-moi", "présente-moi",
                "resume", "résume", "resumer", "résumer", "explique", "expliquer", "explique-moi",
                "explique moi", "but du projet", "objectif du projet", "projet", "projets",
                "rifaccess", "utilite", "utilité", "finalite", "finalité", "systeme", "système",
                "what is rifaccess", "what is this", "what is it", "what does this system",
                "what does it do", "how does it work", "how does this work", "how it works",
                "explain", "tell me about", "overview", "purpose", "project", "system"),
}

# Specific concepts must keep their deterministic tool instead of being
# swallowed by a broad "what is / explain" trigger.
CONCEPT_TERMS = (
    "eari", "eori", "abi", "service bundle", "rai", "m1", "m2", "d-017", "d017",
    "mae", "rmse", "auc", "average precision", "contrainte", "contraintes",
    "scenario", "scénario", "plan", "budget", "inondation", "inondations",
    "foret", "forêt", "riviere", "rivière", "site candidat", "sites candidats",
)


PROJECT_TERMS = (
    "rifaccess", "projet", "project", "douar", "commune", "province", "region", "région", "tth",
    "chefchaouen", "al hoceima", "hoceima", "tetouan", "tétouan", "tanger", "assilah",
    "larache", "ouezzane", "fahs", "anjra", "mdiq", "fnideq",
    "r1", "r2", "m1", "m2", "eori", "eari", "rai", "abi", "sig", "gis",
    "scenario", "budget", "equite", "equity", "vulnerabilite", "vulnerability",
    "acces", "access", "sante", "health", "ecole", "school", "college",
    "hopital", "hospital", "site", "sites", "indicateur", "indicator",
    "architecture", "pipeline", "methode", "method", "limite", "limit", "donnee", "data",
    "objectif", "mission", "cartographie", "systeme", "system",
)

GENERAL_PHRASES = (
    "comment fonctionne", "comment marche", "how does it work", "how does this work",
    "how it works", "what is this", "what is it", "what does this do", "what does it do",
    "what is rifaccess", "c est quoi", "qui es tu", "who are you",
)


def looks_in_scope(message: str) -> bool:
    text = _norm(message)
    if any(phrase in text for phrase in GENERAL_PHRASES):
        return True
    for term in PROJECT_TERMS:
        if re.search(r"(?<!\w)" + re.escape(term) + r"(?!\w)", text):
            return True
    return False


def _has_concept(text: str) -> bool:
    for term in CONCEPT_TERMS:
        if re.search(r"(?<!\w)" + re.escape(term) + r"(?!\w)", text):
            return True
    return False


@dataclass
class Intent:
    name: str
    params: dict[str, Any] = field(default_factory=dict)
    entities: list[Entity] = field(default_factory=list)
    raw: str = ""
    confidence: str = "high"

    @property
    def entity(self) -> Entity | None:
        return self.entities[0] if self.entities else None


def _norm(text: str) -> str:
    from api.rag.entities import normalize
    return normalize(text)


def _has(text: str, group: str) -> bool:
    # Word-boundary matching avoids false positives such as "rai" in
    # "contraintes" or "m1" in an arbitrary identifier.
    for word in ACTION_WORDS[group]:
        phrase = word.strip()
        if phrase and re.search(r"(?<!\w)" + re.escape(phrase) + r"(?!\w)", text):
            return True
    return False


def parse_budget(text: str) -> float | None:
    # "8 millions", "8M", "8 m mad", "8000000 MAD"
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*(?:m|million|millions)\b", text, re.IGNORECASE)
    if m:
        return float(m.group(1).replace(",", ".")) * 1_000_000
    # A bare 13-digit douar code is not a budget. Only accept a plain
    # number when it is explicitly framed as money and has a plausible length.
    m = re.search(r"(\d{6,9})\s*(?:mad|dh|dirham)\b", text, re.IGNORECASE)
    if m:
        return float(m.group(1))
    return None


def parse_threshold(text: str, service: str) -> int:
    m = re.search(r"(\d{2,3})\s*(?:min|minutes)", text)
    if m:
        return int(m.group(1))
    return SERVICE_THRESHOLDS[service]


def parse_service(text: str) -> str:
    if any(w in text for w in ("ecole", "école", "ecoles", "écoles", "scolaire", "school")):
        return "school"
    if any(w in text for w in ("college", "collège")):
        return "college"
    if any(w in text for w in ("hopital", "hôpital", "hospital")):
        return "hospital"
    if any(w in text for w in ("route", "piste", "goudron")):
        return "road"
    return "health"


def mentions_service(text: str) -> bool:
    return any(
        w in text
        for w in ("sante", "santé", "health", "dispensaire", "clinique",
                  "centre de sante", "centres de sante",
                  "ecole", "école", "ecoles", "écoles", "scolaire", "school",
                  "college", "collège", "hopital", "hôpital", "hospital",
                  "route", "piste", "goudron")
    )


def parse_objective(text: str) -> str:
    if any(w in text for w in ("equite", "équité", "equity", "vulnerable", "vulnérable", "plus vulnerables")):
        return "equity_first"
    if any(w in text for w in ("equilibre", "équilibré", "balanced", "compromis")):
        return "balanced"
    if any(w in text for w in ("efficace", "efficient", "couverture maximale", "plus de monde")):
        return "efficient"
    return ""


def parse_metric(text: str) -> str:
    if any(w in text for w in ("eori", "eari", "indice de priorite", "indice de priorité",
                               "isole", "isolé", "isolee", "isolée", "isolement",
                               "isolated", "isolation")):
        return "eari"
    if any(w in text for w in ("ancien score", "score historique", "isolation_score")):
        return "old"
    if any(w in text for w in ("ecole", "école", "scolaire")):
        return "school"
    if "hopital" in text or "hôpital" in text:
        return "hospital"
    if "route" in text:
        return "road"
    return "health"


def parse_top_n(text: str, default: int = 5) -> int:
    if re.search(r"\b(?:le|la)\s+plus\b", text, re.IGNORECASE):
        return 1
    m = re.search(r"(?:top|les)\s+(\d{1,2})", text)
    if m:
        return max(1, min(int(m.group(1)), 25))
    m = re.search(r"(\d{1,2})\s+(?:douars|communes|villages)", text)
    if m:
        return max(1, min(int(m.group(1)), 25))
    return default


def parse_confidence(text: str) -> str:
    if "haute confiance" in text or "high confidence" in text:
        return "high"
    if "tous" in text or "toutes" in text or "all" in text:
        return "all"
    return "located"


_PROVINCE_PATTERNS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("Tanger-Assilah", ("tanger assilah", "tanger", "assilah")),
    ("M'diq-Fnideq", ("mdiq fnideq", "m diq fnideq", "mdiq", "m diq", "fnideq")),
    ("Fahs-Anjra", ("fahs anjra", "fahs")),
    ("Al Hoceima", ("al hoceima", "hoceima")),
    ("Chefchaouen", ("chefchaouen",)),
    ("Larache", ("larache",)),
    ("Tétouan", ("tetouan",)),
    ("Ouezzane", ("ouezzane",)),
)


def parse_province(text: str, entities: list[Entity] | None = None) -> str | None:
    if entities:
        for ent in entities:
            if ent.kind == "province":
                return ent.name
    # Do not hijack explicit commune-level queries ("commune de Tétouan") as province.
    if "commune" in text.split() and "province" not in text.split():
        return None
    for canonical, patterns in _PROVINCE_PATTERNS:
        for pat in patterns:
            if re.search(r"(?<!\w)" + re.escape(pat) + r"(?!\w)", text):
                return canonical
    return None


def parse_scope(text: str, province: str | None) -> str | None:
    if any(w in text for w in ("pilote", "pilot")):
        return "pilot"
    if any(w in text for w in ("region tth", "toute la region", "tanger tetouan al hoceima", "tth")):
        return "tth"
    if province:
        return "province"
    return None


def _hydrate_entity(raw_entity: Any) -> Entity | None:
    if raw_entity is None:
        return None
    if isinstance(raw_entity, Entity):
        return raw_entity
    if isinstance(raw_entity, dict) and raw_entity.get("code"):
        return Entity(
            kind=str(raw_entity.get("kind", "douar")),
            code=str(raw_entity["code"]),
            name=str(raw_entity.get("name") or raw_entity["code"]),
            name_ar=raw_entity.get("name_ar"),
            commune=raw_entity.get("commune"),
            province=raw_entity.get("province"),
            confidence=raw_entity.get("confidence"),
            lat=raw_entity.get("lat"),
            lon=raw_entity.get("lon"),
            pilot=bool(raw_entity.get("pilot", False)),
            in_r1=bool(raw_entity.get("in_r1", False)),
        )
    return None


_FOLLOW_UP_PREFIXES = (
    "et ", "et a ", "et à ", "et au ", "et en ", "et pour ", "et si ",
    "pour ", "aussi ", "plutot ", "plutôt ", "meme ", "même ",
    "pareil", "idem", "dans ce cas", "en equite", "en équité",
    "en equilibre", "en équilibre", "en efficace",
)
_FOLLOW_UP_REFS = (
    "ce douar", "cette commune", "cet etablissement", "cet établissement",
    "celui ci", "celui-ci", "celle ci", "celle-ci", "la bas", "là-bas",
)


def _is_follow_up(text: str) -> bool:
    return text.startswith(_FOLLOW_UP_PREFIXES) or any(ref in text for ref in _FOLLOW_UP_REFS)


def route(message: str, entities: list[Entity], history: list[dict[str, Any]] | None = None) -> Intent:
    text = _norm(message)
    original = message.strip()
    service = parse_service(text)
    province = parse_province(text, entities)
    scope = parse_scope(text, province)
    if scope == "pilot" and province is None:
        province = "Chefchaouen"
    params: dict[str, Any] = {
        "service": service,
        "objective": parse_objective(text),
        "metric": parse_metric(text),
        "top_n": parse_top_n(original),
        "budget": parse_budget(original),
        "threshold": parse_threshold(original, service),
        "confidence": parse_confidence(text),
        "province": province,
        "scope": scope,
        "compare": any(w in text for w in ("difference", "différence", "compare", "comparer", "versus", "vs")),
    }
    explicit_threshold = re.search(r"\d{2,3}\s*(?:min|minutes)", original) is not None

    # Follow-up: "et à Tassift ?", "et en équité ?", "et pour les écoles ?"
    is_follow_up = _is_follow_up(text)
    if history and is_follow_up:
        last = history[-1]
        last_params = last.get("params", {}) or {}
        last_entity = _hydrate_entity(last.get("entity"))
        if last_entity and not entities:
            if text.startswith(("et ", "et a ", "et à ", "pour ")) or any(
                ref in text for ref in _FOLLOW_UP_REFS
            ):
                entities = [last_entity]
        if not mentions_service(text) and last_params.get("service"):
            params["service"] = last_params["service"]
        if params["province"] is None:
            prov_ent = next((e for e in entities if e.kind == "province"), None)
            if prov_ent is not None:
                params["province"] = prov_ent.name
            elif not entities and last_params.get("province"):
                params["province"] = last_params["province"]
        if params["scope"] is None and params["province"] is not None:
            params["scope"] = last_params.get("scope") or "province"
        # Re-use a scenario's budget/threshold only when the service did not
        # change; school and health budgets are not interchangeable.
        if (
            last.get("intent") == "scenario"
            and params["service"] == last_params.get("service")
        ):
            if params["budget"] is None:
                params["budget"] = last_params.get("budget")
            if not explicit_threshold and last_params.get("threshold"):
                params["threshold"] = last_params["threshold"]

    # Data policy and explicit refusals take precedence.
    if _has(text, "data_policy"):
        return Intent("data_policy", params, entities, original, "high")
    if _has(text, "off_topic"):
        return Intent("off_topic", params, entities, original, "high")
    if _has(text, "validation"):
        return Intent("limits", params, entities, original, "high")
    if any(p in text for p in ("comment vas tu", "how are you", "ca va", "good morning", "good evening")):
        return Intent("help", params, entities, original, "high")

    if _has(text, "compare"):
        provinces = [entity for entity in entities if entity.kind == "province"]
        communes = [entity for entity in entities if entity.kind == "commune"]
        douars = [entity for entity in entities if entity.kind == "douar"]
        if len(provinces) >= 2:
            return Intent("compare", params, provinces[:2], original, "high")
        if len(communes) >= 2:
            return Intent("compare", params, communes[:2], original, "high")
        if len(douars) >= 2:
            return Intent("compare", params, douars[:2], original, "high")

    # Definitions/metrics before profile, otherwise "profil de X" could be
    # swallowed by a generic question.
    if _has(text, "metrics") and not _has(text, "scenario"):
        return Intent("metrics", params, entities, original, "high")
    if _has(text, "scenario") or params["budget"] is not None:
        return Intent("scenario", params, entities, original, "high")

    if _has(text, "ranking"):
        if "commune" in text and (
            (entities and entities[0].kind in {"commune", "province"}) or entities == []
        ):
            params["ranking_target"] = "commune"
        return Intent("ranking", params, entities, original, "high")

    non_province_entities = [e for e in entities if e.kind != "province"]
    if _has(text, "general") and not non_province_entities and not _has_concept(text):
        return Intent("general", params, entities, original, "high")
    if _has(text, "definition") and not non_province_entities:
        return Intent("definition", params, entities, original, "high")
    if _has(text, "definition") and entities and any(w in text for w in ("eori", "eari", "difference", "différence", "limites", "method", "méthode")):
        return Intent("definition", params, entities, original, "high")

    if _has(text, "constraints"):
        return Intent("constraints", params, entities, original, "high")

    if _has(text, "aggregate"):
        return Intent("aggregate", params, entities, original, "high")

    if history and history[-1].get("intent") == "scenario" and is_follow_up:
        return Intent("scenario", params, entities, original, "high")

    if entities:
        return Intent("profile", params, entities, original, "high")

    if _has(text, "help") or len(text.split()) <= 2:
        return Intent("help", params, entities, original, "high")

    return Intent("unknown", params, entities, original, "low")
