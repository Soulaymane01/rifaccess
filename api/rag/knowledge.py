"""Curated system knowledge and lightweight lexical retrieval.

Only curated, versioned model outputs and definitions are indexed here. Raw
developer docs are intentionally not ingested. Numeric answers always come from
the parameterized tools in `tools.py`, never from this knowledge layer.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from pathlib import Path
from typing import Any

from api.rag import db
from api.rag.config import HANDOFF_DIR, MODELS_ROOT, manifest_path
from api.rag.entities import normalize, tokens
from rifaccess.scaling import TTH_PROVINCES, province_slug, scoped_name

logger = logging.getLogger(__name__)

_FALLBACK_SCOPE: dict[str, Any] = {
    "douars": 792,
    "population": 349519,
    "located": 580,
    "located_population": 263831,
    "unlocated": 212,
    "unlocated_population": 85688,
    "covered_60": 225297,
    "beyond_60": 38534,
    "communes": 27,
    "tth_douars": 3017,
    "tth_population": 1382463,
    "tth_located": 1939,
    "tth_located_population": 924160,
    "tth_unlocated": 1078,
    "tth_unlocated_population": 458303,
    "tth_covered_60": 822350,
    "tth_beyond_60": 101810,
    "tth_rural_communes": 129,
    "tth_communes": 146,
}
_SCOPE_TTL_S = 300.0
_SCOPE_LOCK = threading.Lock()
_SCOPE_CACHE: dict[str, Any] | None = None
_SCOPE_TS = 0.0
_SCOPE_IS_LIVE = False


def _json(path: Path) -> dict[str, Any]:
    if not path.exists():
        logger.warning("RAG metadata file missing: %s", path)
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        logger.warning("Failed to parse RAG metadata file %s: %s", path, exc)
        return {}


def _scope_text(scope: dict[str, Any]) -> str:
    return (
        f"RifAccess couvre toute la région Tanger-Tétouan-Al Hoceima (8 provinces) : "
        f"{scope['tth_douars']:,} douars ({scope['tth_population']:,} habitants), "
        f"{scope['tth_rural_communes']} communes rurales avec diagnostic R1 (sur {scope['tth_communes']} communes TTH). "
        f"{scope['tth_located']:,} douars sont localisés (lat/lon) et {scope['tth_unlocated']:,} "
        f"sont non localisés ({scope['tth_unlocated_population']:,} habitants). "
        f"Le pilote historique de Chefchaouen compte {scope['douars']} douars, "
        f"{scope['communes']} communes rurales, {scope['population']:,} habitants "
        f"({scope['located']} localisés, {scope['unlocated']} non localisés). "
        "Les douars non localisés n'ont pas de temps de trajet Stage 05 : ils ne "
        "doivent jamais être traités comme 0 min ni recevoir une coordonnée inventée."
    )


def _fetch_scope_from_db() -> tuple[dict[str, Any], bool]:
    try:
        pilot_row = db.fetch_one(
            """
            select count(*) as douars,
                   sum(population) as population,
                   count(*) filter (where lat is not null) as located,
                   sum(population) filter (where lat is not null) as located_population,
                   count(*) filter (where lat is null) as unlocated,
                   sum(population) filter (where lat is null) as unlocated_population,
                   sum(population) filter (where time_health_winter_min <= 60) as covered_60,
                   sum(population) filter (where time_health_winter_min > 60) as beyond_60
            from r1_villages
            where province = 'Chefchaouen'
            """
        ) or {}
        tth_row = db.fetch_one(
            """
            select count(*) as douars,
                   sum(population) as population,
                   count(*) filter (where lat is not null) as located,
                   sum(population) filter (where lat is not null) as located_population,
                   count(*) filter (where lat is null) as unlocated,
                   sum(population) filter (where lat is null) as unlocated_population,
                   sum(population) filter (where time_health_winter_min <= 60) as covered_60,
                   sum(population) filter (where time_health_winter_min > 60) as beyond_60
            from r1_villages
            """
        ) or {}
        pilot_comm = db.fetch_one(
            "select count(*) as n from r1_communes where province = 'Chefchaouen'"
        ) or {}
        rural_comm = db.fetch_one("select count(*) as n from r1_communes") or {}
        all_comm = db.fetch_one("select count(*) as n from tth_communes") or {}
        if not tth_row.get("douars"):
            return dict(_FALLBACK_SCOPE), False
        return (
            {
                "douars": int(pilot_row.get("douars") or _FALLBACK_SCOPE["douars"]),
                "population": int(pilot_row.get("population") or _FALLBACK_SCOPE["population"]),
                "located": int(pilot_row.get("located") or 0),
                "located_population": int(pilot_row.get("located_population") or 0),
                "unlocated": int(pilot_row.get("unlocated") or 0),
                "unlocated_population": int(pilot_row.get("unlocated_population") or 0),
                "covered_60": int(pilot_row.get("covered_60") or 0),
                "beyond_60": int(pilot_row.get("beyond_60") or 0),
                "communes": int(pilot_comm.get("n") or _FALLBACK_SCOPE["communes"]),
                "tth_douars": int(tth_row["douars"]),
                "tth_population": int(tth_row.get("population") or _FALLBACK_SCOPE["tth_population"]),
                "tth_located": int(tth_row.get("located") or 0),
                "tth_located_population": int(tth_row.get("located_population") or 0),
                "tth_unlocated": int(tth_row.get("unlocated") or 0),
                "tth_unlocated_population": int(tth_row.get("unlocated_population") or 0),
                "tth_covered_60": int(tth_row.get("covered_60") or 0),
                "tth_beyond_60": int(tth_row.get("beyond_60") or 0),
                "tth_rural_communes": int(rural_comm.get("n") or _FALLBACK_SCOPE["tth_rural_communes"]),
                "tth_communes": int(all_comm.get("n") or _FALLBACK_SCOPE["tth_communes"]),
            },
            True,
        )
    except Exception:  # noqa: BLE001
        return dict(_FALLBACK_SCOPE), False


def get_scope(force: bool = False) -> dict[str, Any]:
    """Return live scope counts with a TTL cache; retry DB immediately if previous attempt fell back."""
    global _SCOPE_CACHE, _SCOPE_TS, _SCOPE_IS_LIVE, _TFIDF, _TFIDF_MATRIX
    now = time.monotonic()
    with _SCOPE_LOCK:
        if (
            not force
            and _SCOPE_CACHE is not None
            and _SCOPE_IS_LIVE
            and (now - _SCOPE_TS) < _SCOPE_TTL_S
        ):
            return dict(_SCOPE_CACHE)

    fresh, is_live = _fetch_scope_from_db()
    with _SCOPE_LOCK:
        if is_live or _SCOPE_CACHE is None:
            _SCOPE_CACHE = fresh
            _SCOPE_TS = time.monotonic()
            _SCOPE_IS_LIVE = is_live
            SCOPE.clear()
            SCOPE.update(fresh)
            # Keep the scope knowledge chunk synchronized if KNOWLEDGE is already initialized.
            if "KNOWLEDGE" in globals():
                new_text = _scope_text(fresh)
                for item in KNOWLEDGE:
                    if item.get("id") == "scope" and item.get("text") != new_text:
                        item["text"] = new_text
                        _TFIDF = None
                        _TFIDF_MATRIX = None
                        break
        return dict(_SCOPE_CACHE)


SCOPE: dict[str, Any] = dict(_FALLBACK_SCOPE)
SCOPE.update(get_scope())

MANIFEST = _json(HANDOFF_DIR / "manifest.json")
M1_METRICS = _json(MODELS_ROOT / "m1_village_access" / "metrics.json")
M1_REGIONAL_METRICS = _json(MODELS_ROOT / "m1_village_access" / "regional_metrics.json")
M1_TTH_METRICS = _json(MODELS_ROOT / "m1_village_access_tth" / "metrics.json")
M1_TTH_REGIONAL_METRICS = _json(MODELS_ROOT / "m1_village_access_tth_regional" / "regional_metrics.json")
M2_METRICS = _json(MODELS_ROOT / "m2_site_suitability" / "metrics.json")
SCHOOL_METRICS = _json(MODELS_ROOT / "school_site_suitability" / "metrics.json")

PROVINCE_MANIFESTS: dict[str, dict[str, Any]] = {
    p: _json(manifest_path(p)) for p in TTH_PROVINCES
}
PROVINCE_M2_HEALTH: dict[str, dict[str, Any]] = {
    p: _json(MODELS_ROOT / scoped_name("m2_site_suitability", province_slug(p)) / "metrics.json")
    for p in TTH_PROVINCES
}
PROVINCE_M2_SCHOOL: dict[str, dict[str, Any]] = {
    p: _json(MODELS_ROOT / scoped_name("school_site_suitability", province_slug(p)) / "metrics.json")
    for p in TTH_PROVINCES
}

_M1_CV = (M1_METRICS.get("models", {}) or {}).get("m1_full_spatial_cv", {})
_M1_INT = M1_METRICS.get("intervals", {}) or {}
_M1_MAE = _M1_CV.get("mae", 13.9)
_M1_R2 = _M1_CV.get("r2", 0.58)
_M1_COV = _M1_INT.get("calibrated_coverage_80", 0.80)
_M1_WIDTH = _M1_INT.get("calibrated_width_min", 45.5)
_M1_TTH_CV = (M1_TTH_METRICS.get("models", {}) or {}).get("m1_full_spatial_cv", {})
_M1_TTH_MAE = _M1_TTH_CV.get("mae", 13.97)
_M1_TTH_R2 = _M1_TTH_CV.get("r2", 0.56)
_M1_TTH_REG_CV = (
    M1_TTH_REGIONAL_METRICS.get("spatial_cv_metrics", {})
    or M1_REGIONAL_METRICS.get("spatial_cv_metrics", {})
    or {}
)
_M1_REG_CV = M1_REGIONAL_METRICS.get("spatial_cv_metrics", {}) or {}
_M2_CV = M2_METRICS.get("spatial_cv", {}) or {}
_SCHOOL_CV = SCHOOL_METRICS.get("spatial_cv", {}) or {}
_M2_POS = M2_METRICS.get("n_positives", 33)
_SCHOOL_POS = SCHOOL_METRICS.get("n_positives", 142)

KNOWLEDGE: list[dict[str, Any]] = [
    {
        "id": "scope",
        "title": "Périmètre du système (TTH & pilote Chefchaouen)",
        "keywords": "périmètre données douars communes population chefchaouen tth région provinces",
        "text": _scope_text(SCOPE),
        "source": "r1_villages / douars_geolocated / tth_communes / manifest",
    },
    {
        "id": "project",
        "title": "RifAccess — objectif du projet",
        "keywords": "rifaccess projet project objectif but mission aide decision accès services ruraux maroc tth overview purpose",
        "text": (
            "RifAccess est un outil d'aide à la décision pour l'accès aux services "
            "essentiels (santé, école primaire, collège, hôpital, route) en milieu "
            "rural dans la région Tanger-Tétouan-Al Hoceima (8 provinces, avec Chefchaouen "
            "comme pilote initial). Il combine un moteur d'accès SIG (Stage 05), la table R1, "
            "les modèles M1 et M2, l'optimisation R2 par province et une API. Son objectif est de "
            "prioriser les douars et de comparer des scénarios d'implantation sous "
            "budget, seuil de temps et contrainte d'équité. La validation est faite "
            "sur données (desk), pas sur le terrain."
        ),
        "source": "docs/system-report.md / docs/tth-ml-scaleup.md (synthèse curated)",
    },
    {
        "id": "architecture",
        "title": "Architecture du système",
        "keywords": "architecture fonctionne système pipeline données r1 m1 m2 r2 étapes how does it work how it works steps",
        "text": (
            "La chaîne est : données HCP/OSM/DEM → moteur d'accès SIG (trajet à pied "
            "puis route, saisons) → table R1 par douar → M1 (substitut d'accès avec intervalle) → "
            "M2 (pertinence des sites) → R2 (optimisation sous budget, seuil et équité) → "
            "handoff/API. Le système est un outil d'aide à la décision : les chiffres "
            "viennent des tables et du solveur, pas du modèle de langage."
        ),
        "source": "docs/system-report.md (synthèse curated)",
    },
    {
        "id": "r1",
        "title": "R1 — diagnostic d'isolement",
        "keywords": "r1 rai isolement écart isolation gap indice score raison",
        "text": (
            "R1 produit, pour chaque douar, les temps d'accès par service et par saison, "
            "le RAI classique (présence d'un équipement), le RAI temps (seuil politique), "
            "l'Isolation Gap, l'indice d'isolement, un drapeau et des codes de raison. "
            "Le RAI classique mesure la présence ; le RAI temps mesure l'accès réel. "
            "L'écart entre les deux est l'Isolation Gap. Le score historique est "
            "100 × déficit d'accès × (1 + 0,5 × vulnérabilité) / 1,5."
        ),
        "source": "r1_villages / docs/desk-validation.md",
    },
    {
        "id": "eari",
        "title": "EARI — Effective Access & Resilience Index",
        "keywords": "eori eari indice priorité accès saison capacité vulnérabilité isolement isolé",
        "text": (
            "EARI est l'indice de priorité adopté pour R1. Il part du déficit d'accès "
            "historique, ajoute une pénalité de saisonnalité (écart hiver–été du centre "
            "de santé, normalisé par 60 min) et une pénalité de capacité (E2SFCA), puis "
            "amplifie par la vulnérabilité. Formule : access_core = clip(access_deficit "
            "+ 0,20 × seasonal_penalty + 0,10 × capacity_gap, 0, 1) ; EARI = 100 × "
            "access_core × (1 + 0,5 × vulnérabilité) / 1,5. Une vulnérabilité élevée "
            "n'augmente pas l'indice si le déficit d'accès est nul."
        ),
        "source": "src/rifaccess/index.py / r1_villages",
    },
    {
        "id": "m1",
        "title": "M1 — modèle d'accès villageois",
        "keywords": "m1 modèle mae r2 rmse intervalle 80 prédiction surrogate tth pooled",
        "text": (
            "M1 est un modèle LightGBM qui estime le temps d'accès hivernal au centre "
            "de santé lorsque le calcul SIG est incomplet. "
            f"Modèle pooled TTH (8 provinces, 1 939 douars localisés) : MAE {_M1_TTH_MAE:.2f} min, "
            f"R² {_M1_TTH_R2:.2f}. Sur le pilote Chefchaouen : MAE {_M1_MAE:.1f} min, "
            f"R² {_M1_R2:.2f}, intervalle à 80 % couvert à {100*_M1_COV:.1f} %, largeur moyenne {_M1_WIDTH:.1f} min. "
            f"Diagnostic régional sans distance OSM (1 939 lignes) : MAE {_M1_TTH_REG_CV.get('mae', 20.15):.2f} min, "
            f"R² {_M1_TTH_REG_CV.get('r2', 0.083):.3f}, couverture 80 % {100*_M1_TTH_REG_CV.get('interval_80_coverage', 0.804):.1f} %. "
            "C'est un substitut au SIG, pas une vérité terrain ; il sous-estime la queue très isolée."
        ),
        "source": "models/m1_village_access_tth/metrics.json / m1_village_access/metrics.json",
    },
    {
        "id": "m2",
        "title": "M2 — pertinence des sites",
        "keywords": "m2 site suitability auc ap présence pseudo-absence santé école provinces tth",
        "text": (
            f"M2 est un modèle de présence entraîné par province sur les équipements "
            f"existants ({_M2_POS} centres de santé et {_SCHOOL_POS} écoles à Chefchaouen) face "
            "à des pseudo-absences. À Chefchaouen : "
            f"AUC {_M2_CV.get('auc', 0.934):.3f} / AP {_M2_CV.get('average_precision', 0.650):.3f} "
            f"pour la santé ; AUC {_SCHOOL_CV.get('auc', 0.945):.3f} / "
            f"AP {_SCHOOL_CV.get('average_precision', 0.929):.3f} pour les écoles. "
            "Sur les 7 autres provinces : santé AUC de 0,890 (Larache) à 0,999 (Tanger-Assilah), "
            "sauf M'diq-Fnideq (4 centres localisés seulement, AUC 0,375). "
            "Le score est un a priori de faisabilité, pas une optimalité."
        ),
        "source": "models/m2_site_suitability*/metrics.json",
    },
    {
        "id": "r2",
        "title": "R2 — optimisation sous contraintes",
        "keywords": "r2 optimisation mclp budget équité efficacité plan scénario site provinces",
        "text": (
            "R2 choisit un portefeuille de sites candidats par province, avec un "
            "budget, un seuil de temps et une contrainte d'équité. Trois objectifs : "
            "efficace (couvrir le plus de monde), équilibré (compromis), équité d'abord. "
            "Un site par commune. Dans 4 provinces déjà couvertes à 60 min (Tanger-Assilah, "
            "M'diq-Fnideq, Fahs-Anjra, Ouezzane), 0 nouveau site santé est sélectionné. "
            "Les plans sont des options sous un scénario, pas des coordonnées définitives. "
            "Le coût de 4 M MAD par centre de santé et 2 M MAD par école est une hypothèse de capital."
        ),
        "source": "pipelines/11_optimize.py / r2_plans",
    },
    {
        "id": "tth_caveats",
        "title": "Spécificités et réserves de l'extension TTH",
        "keywords": "tth ouezzane al hoceima mdiq fnideq couverture hcp non localisés réserves",
        "text": (
            "À l'échelle TTH (8 provinces), certaines provinces ont des limites de données : "
            "Ouezzane n'a que 20/509 douars localisés (3,9 %) — EARI et R2 ne portent que sur ces 20 douars ; "
            "M'diq-Fnideq ne compte que 16 douars localisés et 4/13 centres de santé localisés (AUC M2 0,375) ; "
            "Al Hoceima dispose des attributs HCP sur 355/429 douars localisés ; "
            "Tanger-Assilah, M'diq-Fnideq, Fahs-Anjra et Ouezzane sélectionnent 0 site R2 santé à 60 min."
        ),
        "source": "docs/tth-ml-scaleup.md / output/handoff/*/manifest.json",
    },
    {
        "id": "equity",
        "title": "Groupe d'équité R2",
        "keywords": "équité vulnérabilité intersection eari groupe équité",
        "text": (
            "Le groupe d'équité santé de R2 est l'intersection « vulnérabilité ∩ EARI » : "
            "douars à la fois vulnérables et fortement isolés. Il est plus étroit que le "
            "quintile de vulnérabilité seul, qui contient beaucoup de douars déjà couverts. "
            "Le groupe est indiqué dans chaque plan par equity_group."
        ),
        "source": "r2_plans.equity_group",
    },
    {
        "id": "confidence",
        "title": "Confiance de géolocalisation et D-017",
        "keywords": "confiance high medium unlocated faible d-017 géolocalisation",
        "text": (
            "Les niveaux de confiance sont high, medium et unlocated. Il n'y a pas de "
            "niveau « low » dans le contrat actuel. Les douars unlocated n'ont pas de "
            "coordonnées ni de temps Stage 05 ; ils sont exclus des calculs de temps et "
            "doivent être signalés, jamais remplacés par 0 ou par une distance euclidienne. "
            "D-017 interdit de substituer une distance à vol d'oiseau aux temps du réseau."
        ),
        "source": "docs/decisions.md D-017 / r1_villages",
    },
    {
        "id": "constraints",
        "title": "Contraintes des sites (D-027)",
        "keywords": "contrainte inondation flood protégé forêt rivière site eligible",
        "text": (
            "R2 exclut par défaut les sites situés dans une aire protégée ou dans la "
            "zone inondable JRC 100 ans. La forêt, la proximité de rivière (100 m) et "
            "la zone 500 ans sont des drapeaux, pas des exclusions automatiques. "
            "Chaque site R2 porte un constraint_status : eligible ou flagged_near_river_100m, "
            "et des colonnes in_protected_area_osm, in_forest_osm, flood_zone_100yr_jrc, "
            "flood_zone_500yr_jrc, dist_river_m. Ces contraintes ne remplacent pas une "
            "vérification foncière."
        ),
        "source": "r2_sites / docs/decisions.md D-027",
    },
    {
        "id": "bundle",
        "title": "Service bundle 0–5",
        "keywords": "service bundle panier 0 5 services seuils route école collège santé hôpital",
        "text": (
            "Le service bundle compte combien des 5 services essentiels sont dans leur "
            "seuil politique : route 30 min, école primaire 30, collège 60, centre de "
            "santé 60, hôpital 120. Il vaut 0 à 5. C'est un indicateur de largeur, "
            "distinct du score continu EARI."
        ),
        "source": "r1_villages.service_bundle",
    },
    {
        "id": "abi",
        "title": "Access Burden Index (ABI)",
        "keywords": "abi access burden charge temps personnes heures fréquence",
        "text": (
            "L'ABI estime la charge annuelle en heures-personnes perdues au-delà des "
            "seuils. Il utilise des fréquences supposées : 180 jours d'école, 2 trajets "
            "santé et 1 trajet hôpital par an. C'est une illustration, pas une mesure "
            "de terrain ; les hypothèses doivent être dites."
        ),
        "source": "r1_villages.abi_total / src/rifaccess/index.py",
    },
    {
        "id": "school",
        "title": "Extension écoles",
        "keywords": "école primaire scolaire enfant moins de 15 30 min 4m",
        "text": (
            "L'extension écoles utilise le même moteur d'accès et une matrice site×douar "
            "tier-agnostique. Le seuil politique est 30 min. La demande est la population "
            "de moins de 15 ans (approximation de l'âge scolaire) et le groupe d'équité "
            "est l'intersection besoin école ∩ school_eari. Le coût est 2 M MAD par école "
            "[hypothèse]."
        ),
        "source": "school_plans / school_sites",
    },
    {
        "id": "limits",
        "title": "Limites et validation",
        "keywords": "limite limites validation terrain desk capacité foncier inondation système",
        "text": (
            "Le système est validé sur données (desk), sans visite de terrain ni enquête. "
            "Ne pas présenter les sites comme validés sur le terrain. Les contraintes de "
            "capacité (personnel, lits, classes), de foncier, d'inondation fine et d'aires "
            "protégées restent incomplètes. Les coûts sont des hypothèses. Les résultats "
            "sont des options de scénario, pas une recommandation de construction."
        ),
        "source": "docs/decisions.md / docs/system-report.md",
    },
    {
        "id": "data_policy",
        "title": "Politique de données",
        "keywords": "données brutes export hcp excel data_supp licence",
        "text": (
            "Les données brutes HCP et data_supp sont internes, non redistribuables. "
            "L'assistant ne doit pas exporter de lignes brutes ni de fichiers Excel. "
            "Il peut utiliser des agrégats communaux et les sorties du projet."
        ),
        "source": "MANIFEST_LOCAL.csv / D-013",
    },
]


_TFIDF = None
_TFIDF_MATRIX = None


def _tfidf_model():
    """Lazy sparse vector index over the curated knowledge chunks.

    TF-IDF is deliberate here: the environment has no embedding model, and a
    sparse vector index adds paraphrase tolerance without a new service. The
    lexical/title score remains in the blend so exact domain terms win.
    """
    global _TFIDF, _TFIDF_MATRIX
    if _TFIDF is None:
        from sklearn.feature_extraction.text import TfidfVectorizer

        documents = [
            normalize(item["title"] + " " + item["keywords"] + " " + item["text"])
            for item in KNOWLEDGE
        ]
        _TFIDF = TfidfVectorizer(
            ngram_range=(1, 2),
            sublinear_tf=True,
            min_df=1,
        )
        _TFIDF_MATRIX = _TFIDF.fit_transform(documents)
    return _TFIDF, _TFIDF_MATRIX


def search(query: str, top_k: int = 3) -> list[dict[str, Any]]:
    q = tokens(query)
    if not q:
        return []
    try:
        vectorizer, matrix = _tfidf_model()
        query_vector = vectorizer.transform([normalize(query)])
        similarities = (matrix @ query_vector.T).toarray().ravel().tolist()
    except Exception:  # noqa: BLE001
        similarities = [0.0] * len(KNOWLEDGE)

    scored = []
    for index, item in enumerate(KNOWLEDGE):
        title = tokens(item["title"])
        keywords = tokens(item["keywords"])
        body = tokens(item["text"])
        title_hits = len(q & title)
        keyword_hits = len(q & keywords)
        body_hits = len(q & body)
        lexical = (4.0 * title_hits + 2.0 * keyword_hits + 0.5 * body_hits) / max(1, len(q))
        similarity = float(similarities[index]) if index < len(similarities) else 0.0
        if lexical or similarity >= 0.08:
            # Exact title/keyword hits still dominate; TF-IDF handles paraphrases.
            scored.append((lexical + 3.0 * similarity, item))
    scored.sort(key=lambda x: -x[0])
    return [item for _, item in scored[:top_k]]


def base_context() -> str:
    """Compact, curated context for open-ended LLM explanations."""
    get_scope()
    wanted = ("project", "scope", "architecture", "limits", "data_policy")
    items = [item for item in KNOWLEDGE if item["id"] in wanted]
    return "\n\n".join(f"**{item['title']}** — {item['text']}" for item in items)


def snapshot() -> dict[str, Any]:
    return {
        "scope": get_scope(),
        "manifest_schema": MANIFEST.get("schema_version"),
        "headline": MANIFEST.get("headline", {}),
        "m1": M1_METRICS,
        "m2": M2_METRICS,
        "school": SCHOOL_METRICS,
    }


def metrics_summary(province: str | None = None) -> dict[str, Any]:
    target_manifest = PROVINCE_MANIFESTS.get(province or "", MANIFEST) if province else MANIFEST
    h = target_manifest.get("headline", {})
    m1 = (M1_METRICS.get("models", {}) or {}).get("m1_full_spatial_cv", {})
    m1_tth = (M1_TTH_METRICS.get("models", {}) or {}).get("m1_full_spatial_cv", {})
    m1_tth_int = M1_TTH_METRICS.get("intervals", {}) or {}
    m1_reg_src = M1_TTH_REGIONAL_METRICS or M1_REGIONAL_METRICS
    m1_reg = m1_reg_src.get("spatial_cv_metrics", {}) if isinstance(m1_reg_src.get("spatial_cv_metrics"), dict) else {}
    m2_src = PROVINCE_M2_HEALTH.get(province or "", M2_METRICS) if province else M2_METRICS
    school_src = PROVINCE_M2_SCHOOL.get(province or "", SCHOOL_METRICS) if province else SCHOOL_METRICS
    m2 = m2_src.get("spatial_cv", {}) if isinstance(m2_src.get("spatial_cv"), dict) else {}
    sc = school_src.get("spatial_cv", {}) if isinstance(school_src.get("spatial_cv"), dict) else {}
    return {
        "province": province,
        "r1_gap_all_pp": h.get("r1_gap_winter_all_pp"),
        "r1_gap_high_pp": h.get("r1_gap_winter_high_confidence_pp"),
        "m1_mae": m1.get("mae"),
        "m1_r2": m1.get("r2"),
        "m1_coverage_80": (M1_METRICS.get("intervals", {}) or {}).get("calibrated_coverage_80"),
        "m1_tth_mae": m1_tth.get("mae"),
        "m1_tth_r2": m1_tth.get("r2"),
        "m1_tth_spearman": m1_tth.get("spearman"),
        "m1_tth_coverage_80": m1_tth_int.get("calibrated_coverage_80") or 0.80,
        "m1_regional_mae": m1_reg.get("mae"),
        "m1_regional_r2": m1_reg.get("r2"),
        "m1_regional_coverage_80": m1_reg.get("interval_80_coverage"),
        "m1_regional_rows": m1_reg_src.get("inference_rows"),
        "m1_regional_located": m1_reg_src.get("located_predictions"),
        "m2_auc": m2.get("auc") if m2 else None,
        "m2_ap": m2.get("average_precision") if m2 else None,
        "m2_positives": m2_src.get("n_positives"),
        "school_auc": sc.get("auc") if sc else None,
        "school_ap": sc.get("average_precision") if sc else None,
        "school_positives": school_src.get("n_positives"),
        "eari": h.get("r1_eari"),
        "province_m1_mae": h.get("m1_mae_all_min") if province else None,
        "province_m1_r2": h.get("m1_r2_all") if province else None,
        "province_m1_cov80": h.get("m1_interval_80_coverage") if province else None,
        "scope": get_scope(),
    }
