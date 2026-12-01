"""Entity resolution for villages, communes and facilities.

A compact lexical index, not a vector database: names are normalized (French
accents, Beni/Bni variants, Arabic diacritics) and scored against the query.
This is deliberate for the MVP — exact identifiers matter more than semantic
similarity when a wrong douar would change a decision.
"""

from __future__ import annotations

import re
import threading
import unicodedata
from dataclasses import dataclass, field
from difflib import SequenceMatcher

from api.rag import db

STOPWORDS = {
    "le", "la", "les", "de", "du", "des", "d", "l", "a", "au", "aux", "dans",
    "pour", "sur", "et", "ou", "the", "of", "to", "in", "on", "avec", "sans",
    "quel", "quelle", "quels", "quelles", "est", "sont", "un", "une", "des",
    "douar", "commune", "village", "localite", "localité", "profil", "info",
    "informations", "donne", "donner", "moi", "svp", "merci",
    "que", "ce", "qui", "quoi", "comment", "combien", "quel", "quelle",
    "quels", "quelles", "son", "sa", "ses", "leur", "leurs", "y",
    "parle", "parler", "presente", "presenter", "connais", "connaitre",
    "info", "infos", "propos", "me", "mon", "ma", "mes",
}

# Names that are too generic to identify one facility. They are only matched
# through an explicit facility code, never through a name.
GENERIC_FACILITY_NAMES = {
    "ecole", "school", "centre de sante", "centre sante", "dispensaire",
    "hopital", "hospital", "college", "lycee",
}

FACILITY_MENTIONS = {
    "ecole", "ecoles", "school", "college", "colleges", "lycee", "lycees",
    "centre", "centres", "sante", "hopital", "hopitaux", "dispensaire",
    "etablissement", "etablissements", "facility", "csr", "dr",
}


def content_words(text: object) -> str:
    """Normalized query without filler words, for name matching."""
    words = [w for w in normalize(text).split() if w not in STOPWORDS and len(w) >= 2]
    return " ".join(words)

ARABIC_DIACRITICS = re.compile(r"[\u0617-\u061A\u064B-\u0652\u0670\u0640]")


def normalize(text: object) -> str:
    """Normalize French/Arabic text for matching."""
    s = str(text or "")
    s = ARABIC_DIACRITICS.sub("", s)
    s = s.replace("أ", "ا").replace("إ", "ا").replace("آ", "ا")
    s = s.replace("ى", "ي").replace("ة", "ه")
    s = unicodedata.normalize("NFKD", s)
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    s = s.lower()
    s = s.replace("beni", "bni").replace("benî", "bni")
    s = s.replace("ait", "ait").replace("aït", "ait")
    s = re.sub(r"[^a-z0-9\u0600-\u06FF]+", " ", s)
    return " ".join(s.split())


def tokens(text: object, drop_stop: bool = True) -> set[str]:
    out = set()
    for token in normalize(text).split():
        if len(token) < 2:
            continue
        if drop_stop and token in STOPWORDS:
            continue
        out.add(token)
    return out


@dataclass
class Entity:
    kind: str
    code: str
    name: str
    name_ar: str | None = None
    commune: str | None = None
    province: str | None = None
    confidence: str | None = None
    lat: float | None = None
    lon: float | None = None
    pilot: bool = False
    _name_norm: str = field(default="", repr=False)
    _ar_norm: str = field(default="", repr=False)
    _commune_norm: str = field(default="", repr=False)
    _tokens: set[str] = field(default_factory=set, repr=False)

    def __post_init__(self) -> None:
        self._name_norm = normalize(self.name)
        self._ar_norm = normalize(self.name_ar or "")
        self._commune_norm = normalize(self.commune or "")
        text = " ".join(filter(None, [self.name, self.name_ar, self.commune, self.province]))
        self._tokens = tokens(text)


class EntityIndex:
    def __init__(self) -> None:
        self.entities: list[Entity] = []
        self.by_code: dict[str, Entity] = {}
        self._load()

    def _add(self, entity: Entity) -> None:
        self.entities.append(entity)
        self.by_code[entity.code] = entity

    def _load(self) -> None:
        pilot_names = {
            str(row["douar_code"]): row.get("douar_name_ar")
            for row in db.fetch_all("select douar_code, douar_name_ar from r1_villages")
        }
        pilot_codes = set(pilot_names)
        pilot_communes = {
            str(row["commune_code"])
            for row in db.fetch_all("select commune_code from r1_communes")
        }
        for row in db.fetch_all(
            """
            select douar_code, douar_ar, commune_fr, province_fr, confidence, lat, lon
            from douars_geolocated
            """
        ):
            code = str(row["douar_code"])
            preferred_ar = pilot_names.get(code) or row.get("douar_ar")
            self._add(Entity(
                kind="douar", code=code, name=preferred_ar or code,
                name_ar=preferred_ar, commune=row.get("commune_fr"),
                province=row.get("province_fr"), confidence=row.get("confidence"),
                lat=row.get("lat"), lon=row.get("lon"), pilot=code in pilot_codes,
            ))
        for row in db.fetch_all(
            "select commune_code, commune_name_fr, commune_name_ar, province from tth_communes"
        ):
            self._add(Entity(
                kind="commune", code=str(row["commune_code"]),
                name=row.get("commune_name_fr") or str(row["commune_code"]),
                name_ar=row.get("commune_name_ar"), province=row.get("province"),
                pilot=str(row["commune_code"]) in pilot_communes,
            ))
        for row in db.fetch_all(
            "select facility_id, name, type, commune_code, province from facilities_tth"
        ):
            self._add(Entity(
                kind="facility", code=str(row["facility_id"]),
                name=row.get("name") or str(row["facility_id"]),
                commune=row.get("commune_code"), province=row.get("province"),
                confidence=None,
            ))

    def find(self, query: str, limit: int = 5) -> list[tuple[Entity, float]]:
        if not query or not str(query).strip():
            return []
        q_norm = content_words(query)
        q_tokens = tokens(query)
        if not q_norm:
            return []
        mentions_facility = bool(q_tokens & FACILITY_MENTIONS)

        # Exact code / identifier lookup.
        compact = re.sub(r"\s+", "", str(query))
        if compact in self.by_code:
            return [(self.by_code[compact], 1.0)]
        for match in re.findall(r"\b\d{7,13}\b", str(query)):
            if match in self.by_code:
                return [(self.by_code[match], 1.0)]
        if compact.isdigit():
            candidates = [e for code, e in self.by_code.items() if code == compact]
            if candidates:
                return [(candidates[0], 1.0)]

        scored: list[tuple[Entity, float]] = []
        for entity in self.entities:
            name = entity._name_norm
            ar = entity._ar_norm
            if not name and not ar:
                continue
            best = 0.0
            for candidate in (name, ar):
                if not candidate:
                    continue
                if q_norm == candidate:
                    best = max(best, 1.0)
                elif q_norm in candidate or candidate in q_norm:
                    best = max(best, 0.92)
                else:
                    ratio = SequenceMatcher(None, q_norm, candidate).ratio()
                    overlap = len(q_tokens & entity._tokens) / max(1, len(q_tokens))
                    best = max(best, 0.55 * ratio + 0.45 * overlap)
            # A commune/province mention helps only slightly; it must not
            # outrank a village name.
            if entity._commune_norm and entity._commune_norm in q_norm:
                best += 0.03
            if entity.kind == "douar" and "commune" in q_norm.split():
                best -= 0.15
            if entity.kind == "commune":
                if "commune" not in q_norm.split():
                    best -= 0.04
                if not entity.pilot:
                    # Prefer communes inside the pilot when a name is ambiguous;
                    # exact matches still pass and are reported as outside pilot.
                    best -= 0.06
            if entity.kind == "facility":
                if not mentions_facility:
                    continue
                if entity._name_norm in GENERIC_FACILITY_NAMES:
                    best -= 0.45
            if best >= 0.60:
                scored.append((entity, min(best, 1.0)))
        scored.sort(
            key=lambda item: (
                -item[1],
                item[0].kind != "douar",
                not item[0].pilot,
                len(item[0].name),
                item[0].code,
            )
        )
        return scored[:limit]

    def best(self, query: str, kind: str | None = None) -> Entity | None:
        results = self.find(query)
        if kind:
            results = [(e, s) for e, s in results if e.kind == kind]
        return results[0][0] if results else None


_INDEX: EntityIndex | None = None
_INDEX_LOCK = threading.Lock()


def get_index() -> EntityIndex:
    global _INDEX
    with _INDEX_LOCK:
        if _INDEX is None:
            _INDEX = EntityIndex()
        return _INDEX


def invalidate_index() -> None:
    """Clear the cached entity index so the next lookup reloads from PostGIS."""
    global _INDEX
    with _INDEX_LOCK:
        _INDEX = None


def reload_index() -> EntityIndex:
    """Rebuild the entity index from PostGIS and swap it in atomically."""
    global _INDEX
    fresh = EntityIndex()
    with _INDEX_LOCK:
        _INDEX = fresh
        return _INDEX
