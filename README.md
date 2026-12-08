# RifAccess / SihaMap — Datathon Data-Territoires 2026

**Territoire :** Tanger-Tétouan-Al Hoceima (TTH / TTA), Maroc.
**Question :** où implanter ou envoyer un service pour que les villages les plus isolés soient desservis en premier ?
**Livrable :** dashboard web, API PostGIS/FastAPI, assistant RAG local, PWA installable et hors ligne.

**Dépôt public :** <https://github.com/Soulaymane01/rifaccess>
**Notice données :** [DATA_NOTICE.md](DATA_NOTICE.md)

> **Vous êtes juré ou pressé ?**
> Suivez **[RUN_GUIDE.md](RUN_GUIDE.md)** : lancement Docker, URL, script de démo en 5 minutes et dépannage.
> Les chiffres officiels et les pièges à éviter sont dans **[docs/canonical-numbers.md](docs/canonical-numbers.md)**.

---

## Deux périmètres, à ne jamais mélanger

| Périmètre | Ce que c’est | Où le voir |
|---|---|---|
| **Produit TTH** | 8 provinces, 3 017 douars, 1 939 localisés, 1 078 sans coordonnées, 129 communes rurales, 1 382 463 habitants, **216 plans santé + 216 plans école** | Dashboard, API, PWA |
| **Pilote Chefchaouen** | Validation méthodologique détaillée : 792 douars, 580 localisés, 212 sans coordonnées, 27 plans | Rapport final, one-page brief, docs de validation |

**Chiffres d’impact TTH :** 101 810 personnes à plus de 60 min d’un centre de santé en hiver ; 30 235 enfants à plus de 30 min d’une école primaire ; 104 douars en double désavantage santé et 102 en double désavantage école.

**Chiffres de validation pilote :** écart hiver de 22,7 pp en haute confiance (26,1 pp tous localisés) ; 38 534 personnes à plus de 60 min ; 13 383 enfants à plus de 30 min.

Les tableaux complets, les sources et les règles d’usage sont dans **[docs/canonical-numbers.md](docs/canonical-numbers.md)**.

---

## Ce que fait le produit

- **Dashboard** : vue TTH, KPI, exposition saisonnière, services, EARI, communes prioritaires, santé et école.
- **Carte** : 1 939 douars localisés, pentes/relief, routes, saisons, itinéraires réels marche + véhicule, recherche et fiches douar/commune.
- **Douars prioritaires** : table complète, recherche, filtres, détail, export CSV.
- **Scénarios** : 27 plans par province (santé et école), budgets 4/8/12 M MAD, seuils 60/90/120 min, trade-off efficacité / équité, sites et contraintes.
- **Fiche de synthèse** : région, province ou commune ; 6 KPI, carte EARI, plans, hypothèses, impression A4/PDF.
- **Méthode & limites** : chaque indicateur, modèle, validation, sensibilité, licence et limite.
- **Assistant RAG** : réponses sourcées sur les douars, agrégats, scénarios, modèles et définitions ; outils SQL déterministes, LLM local optionnel.
- **PWA** : installation, plein écran, cache des routes/données, page hors ligne.

---

## Ce qui est déjà fait

| Brique | État |
|---|---|
| Données TTH | 3 017 douars, 129 communes rurales, 146 polygones de communes, 1 502 équipements, DEM 30 m, 8 provinces ; géolocalisation avec niveaux de confiance |
| Moteur d’accès | marche Tobler + réseau routier OSM, 5 services, 3 saisons, itinéraires réels marche + véhicule |
| R1 / M1 | EARI, gap distance–accès, raisons d’isolement, M1 pooled avec validation spatiale et intervalles à 80 % |
| M2 / R2 | sites candidats, contraintes aires protégées/crue, MCLP sous budget et équité ; 216 plans santé + 216 plans école |
| Produit | dashboard, carte, liste, fiche, scénarios, méthode, assistant, PWA |
| API / PostGIS | endpoints TTH, solveur de scénarios, healthcheck, contrat handoff v1.6.0 |
| RAG | outils SQL, sources, streaming, LLM local optionnel |
| Qualité | tests backend, typecheck/build, mobile, accessibilité Axe, PWA hors ligne |

---

## Démarrage rapide

### A. Pile complète Docker — recommandé pour le jury

```bash
docker compose up -d --build
docker compose ps
```

Attendez que `postgis` soit **healthy**, puis chargez les données PostGIS une fois :

```bash
docker compose exec api python scripts/01_load_postgis.py
docker compose exec api python scripts/01_load_postgis.py --check
```

Ouvrez **http://localhost:5175/**.

| Service | URL |
|---|---|
| Dashboard | http://localhost:5175/ |
| API Swagger | http://localhost:8000/docs |
| RAG Swagger | http://localhost:8001/docs |
| Santé API | http://localhost:8000/api/v1/health |
| Santé RAG | http://localhost:8001/api/v1/health |

Le dashboard peut aussi fonctionner **sans API** (service arrêté) grâce au fallback fichiers ; dans Docker, chargez PostGIS avant la démo pour éviter une API vide. Le chargement est nécessaire pour l’API et le solveur en direct. Voir **[RUN_GUIDE.md](RUN_GUIDE.md)** pour les détails, Ollama, les ports et le dépannage.

### B. Frontend seul — revue rapide

```bash
cd dashboard
npm ci
npm run dev
```

Ouvrez **http://localhost:5175/**. Le dashboard, la carte, la liste, la fiche, la méthode et les scénarios précalculés fonctionnent sans backend.

### C. Build de production / PWA

```bash
cd dashboard
npm ci
npm run typecheck
npm run build
npm start
```

`npm start` sert `out/` sur **http://localhost:5175/**. Le service worker n’est enregistré qu’en production, jamais en `npm run dev`.

---

## Documentation

| Document | Contenu |
|---|---|
| **[RUN_GUIDE.md](RUN_GUIDE.md)** | **Guide unique de lancement et de démo pour le jury** : prérequis, Docker, frontend seul, script 5 min, PWA, tests, dépannage. |
| **[docs/canonical-numbers.md](docs/canonical-numbers.md)** | Chiffres officiels TTH et pilote, sources, erreurs à ne pas faire. |
| **[dashboard/README.md](dashboard/README.md)** | Dashboard : routes, données, PWA, mobile, limites, structure du code. |
| **[docs/final-report.md](docs/final-report.md)** | Rapport final du **pilote Chefchaouen** : constat, méthode, résultats, pitch. |
| **[docs/system-report.md](docs/system-report.md)** | Rapport système : données, GIS, M1/R1, M2, R2, validation. |
| **[docs/tth-ml-scaleup.md](docs/tth-ml-scaleup.md)** | Passage à l’échelle TTH : 8 provinces, M1 pooled, R1/M2/R2, handoffs. |
| **[docs/platform-handoff.md](docs/platform-handoff.md)** | Contrat dashboard/API et démarrage de la stack plateforme. |
| **[docs/rag-backend.md](docs/rag-backend.md)** | Assistant RAG : outils, sources, streaming, limites. |
| **[docs/README.md](docs/README.md)** | Index complet de la documentation. |
| **[docs/one-page-brief.md](docs/one-page-brief.md)** | Brief décideur du pilote Chefchaouen. |

---

## Structure du dépôt

```text
.
├── RUN_GUIDE.md              # guide de lancement / démo (jury)
├── README.md                 # ce fichier
├── docker-compose.yml        # PostGIS + API + RAG + frontend
├── Dockerfile                # backend FastAPI + frontend Nginx
├── Makefile                  # raccourcis data / tests / dashboard
├── api/                      # FastAPI, RAG, endpoints, sécurité
├── src/rifaccess/            # package Python partagé (config, geo)
├── pipelines/                # étapes data → GIS → M1/R1 → M2/R2
├── scripts/                  # téléchargement, chargement PostGIS, checks
├── tests/                    # tests API, intégrité, solveur, RAG
├── output/
│   ├── handoff/              # contrat CSV/JSON (pilote + 8 provinces)
│   ├── tables/               # tables de validation / méthode
│   └── maps/                 # cartes de restitution
├── dashboard/                # Next.js 16 : dashboard + PWA
│   ├── data/                 # couches dérivées suivies
│   ├── public/               # manifest, SW, offline, icônes
│   └── src/                  # pages, composants, store, data client
├── docs/                     # documentation méthode, données, RAG, pitch
└── config/                   # paramètres, sources, CRS
```

---

## Statut (8 décembre 2026)

- **Données TTH** : 3 017 douars, 1 939 localisés, 1 078 sans coordonnées, 129 communes, 8 provinces.
- **Produit** : dashboard, carte, liste, fiche, scénarios, méthode, assistant, PWA.
- **Plans** : 216 santé + 216 école (27 par province).
- **API/PostGIS** : endpoints TTH, solveur de scénarios, healthcheck.
- **RAG** : outils SQL, sources, streaming, LLM local optionnel.
- **Qualité** : `npm run typecheck` et `npm run build` passent ; 133 tests backend passent, 1 skip attendu ; 7 routes sans erreur ; mobile 390×844 / 360×800 / 844×390 ; Axe 4.10.3 : 0 violation desktop/mobile ; Chrome : 0 erreur d’installabilité PWA ; hors ligne : 7 routes + scénarios + méthode.
- **Limites** : validation desk uniquement, capacité/foncier/forêt non modélisés, coût 4 M MAD hypothèse, 1 078 douars sans coordonnées exclus des taux principaux, fond de carte externe.

---

## Reproduire l’analyse

```bash
# Données (si nécessaire)
make data
make data-check

# Environnement Python 3.11
python3.11 -m venv .venv
.venv/bin/pip install -r requirements.txt

# Tests
.venv/bin/pytest -q

# Dashboard
cd dashboard && npm ci && npm run dev
```

Les étapes détaillées des pipelines sont dans `pipelines/`, `docs/tth-ml-scaleup.md` et `docs/architecture/rifaccess-system-architecture.md`.

---

## Équipe

| Nom | Rôle | Périmètre |
|---|---|---|
| **Soulaymane** | ML + Team Lead | Feature store, M1/R1, M2, MCLP, validation |
| **Mohamed** | Geo | Données, CRS, géolocalisation des douars, coût surface, moteur d’accès |
| **Taha** | Platform | Pipeline, PostGIS, API, déploiement, reproductibilité |
| **Rim** | Product | Dashboard, MapLibre, UX, narration, pitch |

Voir **[docs/team.md](docs/team.md)** pour le RACI et le planning.

---

## Limites et honnêteté

RifAccess est un **outil de priorisation**, pas un plan de construction :

- pas de validation terrain ni d’entretiens ;
- capacité, personnel, foncier et domaines forestiers manquants ;
- coût de 4 M MAD par centre : hypothèse, et le portefeuille est sensible au coût ;
- sites = options sous un scénario, pas des coordonnées définitives ;
- 1 078 douars sans coordonnées (458 303 personnes) sont comptés séparément, jamais imputés ;
- le fond satellite/terrain dépend d’internet ; la PWA garde les données et les couches locales.

**Phrase de clôture :** *le trade-off est robuste ; les coordonnées sont un scénario, pas une certitude.*
