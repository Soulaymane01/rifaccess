# RifAccess — guide de lancement

**But :** lancer le projet et vérifier l'essentiel.  
**Dépôt :** <https://github.com/Soulaymane01/rifaccess>  
**Tag :** `datathon-2026-submission`

## 1. Prérequis

- Docker + Docker Compose, 8 Go d'espace libre, 4 Go de RAM.
- Ports libres : **5175**, **8000**, **8001**, **5433**.
- Internet pour le premier build, les tuiles de carte et les polices.

## 2. Lancement Docker (recommandé)

Depuis la racine du dépôt :

```bash
docker compose up -d --build
docker compose ps
```

Attendre que `postgis` soit **healthy**, puis charger les données une fois :

```bash
docker compose exec api python scripts/01_load_postgis.py
docker compose exec api python scripts/01_load_postgis.py --check
```

Ouvrir **http://localhost:5175/**.

| Service | URL |
|---|---|
| Dashboard | http://localhost:5175/ |
| API Swagger | http://localhost:8000/docs |
| RAG Swagger | http://localhost:8001/docs |
| Santé API | http://localhost:8000/api/v1/health |

Le dashboard fonctionne aussi sans API (service arrêté), grâce aux fichiers
versionnés. Charger PostGIS est nécessaire pour l'API et le solveur en direct.

## 3. Frontend seul (sans backend)

```bash
cd dashboard
npm ci
npm run dev
```

Ouvrir **http://localhost:5175/**. Le dashboard, la carte, la liste, la fiche,
la méthode et les scénarios précalculés fonctionnent ; l'assistant et le
solveur en direct sont indisponibles.

## 4. Build de production / PWA

```bash
cd dashboard
npm ci
npm run typecheck
npm run build
npm start
```

Le service worker n'est enregistré qu'en production, jamais avec `npm run dev`.
L'installation PWA nécessite `localhost` ou HTTPS.

## 5. Vérification rapide

1. Dashboard : 6 KPI visibles, dont 101 810 personnes > 60 min et 30 235 enfants
   > 30 min.
2. Douars : 1 939 lignes, recherche, filtres, détail, export CSV.
3. Carte : carte visible, recherche d'un douar, fiche et itinéraire.
4. Scénarios : 3 plans santé pour Chefchaouen.
5. Fiche : 6 KPI, sélection région/province/commune, impression PDF.
6. Méthode : sections et tableaux chargés.
7. Assistant : état « En ligne » si le RAG est lancé.

## 6. Documentation dans le dépôt

| Sujet | Fichier |
|---|---|
| Vue d'ensemble | `README.md` |
| Données et sources | `docs/data.md`, `config/sources.json`, `data/raw/MANIFEST.csv` |
| Rapport final (pilote) | `docs/final-report.md` |
| Rapport système | `docs/system-report.md` |
| Chiffres officiels TTH / pilote | `docs/canonical-numbers.md` |
| Passage à l'échelle TTH | `docs/tth-ml-scaleup.md` |
| Dashboard / PWA | `dashboard/README.md` |
| Contrat dashboard/API | `docs/platform-handoff.md` |
| Assistant RAG | `docs/rag-backend.md` |
| Index complet | `docs/README.md` |

Les données détaillées sont dans `data/`, `output/handoff/` et
`output/tables/`. Les cartes sont dans `output/maps/`.

## 7. Dépannage

| Symptôme | Solution |
|---|---|
| Docker daemon absent | Démarrer Docker Desktop / `sudo systemctl start docker` |
| Port 5175 occupé | Arrêter l'autre processus |
| API connectée mais tables vides | Lancer `docker compose exec api python scripts/01_load_postgis.py` |
| Assistant hors ligne | Vérifier `docker compose logs rag` ; Ollama est optionnel |
| Carte vide | Vérifier la connexion internet ; les couches locales restent visibles |
| PWA non proposée | Utiliser `localhost` ou HTTPS |
| Ancienne version | Fermer/rouvrir l'app ou vider les données du site |

Réinitialisation complète (supprime la base locale) :

```bash
docker compose down -v
docker compose up -d --build
docker compose exec api python scripts/01_load_postgis.py
```

## 8. Limites

Validation desk uniquement ; capacité/personnel/classes, foncier et forêt non
modélisés ; coût de 4 M MAD par centre = hypothèse ; 1 078 douars sans
coordonnées comptés à part ; sites = options sous scénario, pas coordonnées de
construction. Voir `docs/canonical-numbers.md` et `DATA_NOTICE.md`.
