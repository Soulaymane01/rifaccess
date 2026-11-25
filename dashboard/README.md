# `dashboard/` — planner interface

Not built yet. The design is in `../docs/visuals/rifaccess-technical-map.png` and `../docs/visuals/rifaccess-village-story.png`.

## Screens

1. **Regional overview** — isolation choropleth, commune ranking, filters.
2. **Douar profile** — access times, score, reasons, needs, confidence.
3. **Siting studio** — budget slider, facility type, equity constraint, three plans.
4. **Convoy planner** — optional add-on; circuits and unmet need.
5. **Method and data** — sources, model cards, limits.

## Reference stack

- Next.js + TypeScript
- MapLibre GL JS + deck.gl
- PMTiles for vector layers, COG for rasters
- Recharts for the charts
- FastAPI + PostGIS behind the scenario calls

## Rule

The dashboard must work without its author. If a screen needs a manual file or a notebook, it is not done.

---

## Page 1 : carte d'enclavement (en place)

Responsable : Rim (produit / frontend).
Lit le contrat `output/handoff/` (schema 1.x) : `r1_villages.csv`, `r1_communes.csv`, `manifest.json`.

## Lancer

Depuis la **racine du dépôt** (pas depuis `dashboard/`) :

```bash
python -m http.server 5173
```

Puis ouvrir <http://localhost:5173/dashboard/>.
Le port 5173 évite le conflit avec l'API (port 8000) et figure déjà dans sa liste CORS.

Rien à installer : HTML/CSS/JS simple, MapLibre GL 4.7 chargé depuis unpkg.
Il faut Internet pour MapLibre, le fond satellite (Esri) et le relief (AWS Terrain Tiles), tous gratuits et sans clé API.
Ouvrir `index.html` en double-clic (`file://`) ne marche pas : le navigateur bloque la lecture des CSV.

## Fichiers

| Fichier | Rôle |
|---|---|
| `index.html` | structure de la page |
| `styles.css` | style « verre dépoli » sur la carte 3D |
| `config.js` | **choix produit** : seuil, niveaux d'isolement, indicateurs, vue initiale, fonds de carte |
| `app.js` | chargement des données, carte, fiche village, fiche commune, recherche, filtres |
| `data/communes.geojson` | contours des 28 communes de la province (27 rurales du pilote + Chefchaouen ville), simplifiés, depuis `data/interim/osm/tth_communes.geojson` |
| `data/access_health_winter.png`, `access_health_summer.png`, `access_health.json` | surface de temps d'accès au centre de santé (90 m), depuis `data/interim/rasters/chefchaouen_access_health_*.tif` (étape 05, Mohamed), reprojetée d'UTM 30N vers la carte et découpée sur la province. Contrôle : écart médian de 2,2 min avec les temps des 792 douars. |
| `data/season_times.csv`, `severe_summary.json` | temps d'été et de « neige forte » pour l'hôpital, l'école, le collège et la route (et neige forte pour le centre de santé), depuis `douars_access_chefchaouen.csv` (étape 05). Gardés seulement là où le temps d'hiver du fichier égale celui du contrat : hôpital et route 792/792, santé 765, école 670, collège 658. Ailleurs, la fiche affiche « non calculé » en gris. (`health_severe.csv` est l'ancienne version, inutilisée.) |
| `data/health_legs.csv` | détail marche + véhicule du trajet au centre de santé (étape 05), mêmes 765 douars. |
| `data/facilities.geojson` | 452 équipements autour du pilote (santé, hôpitaux, écoles, collèges), depuis `data/interim/facilities_tth.geojson` |

## Ce que fait la page

- Fond coloré « Temps d'accès » : la carte de Mohamed, qui change avec le bouton été / hiver.
- Couches activables : contours des communes (couleur = part de la population au-delà de 60 min), centres de santé et hôpitaux, écoles et collèges.
- Carte 3D satellite + relief, douars colorés selon l'indicateur choisi, taille = population.
- Indicateurs : score d'isolement, temps au centre de santé (été / hiver), hôpital, école primaire, route.
- Filtre par confiance de géolocalisation ; les douars à faible confiance sont semi-transparents.
- Fiche village : score, niveau, confiance, temps observés, intervalle M1 (80 %), raisons de l'isolement.
- Fiche commune (via la recherche ou depuis une fiche village) : rang de priorité R1, couverture à 60 min été/hiver.
- « Qui est enclavé ? » : répartition de la population par niveau, suit le filtre de confiance.
- Chiffre clé : habitants à plus de 60 min d'un centre de santé en hiver (52 980, recalculé depuis `r1_villages.csv`).

## Règles du contrat respectées

- M1 affiché comme une **fourchette** (p10–q90, bornée à 0), jamais comme une promesse ; les temps affichés en grand sont les temps observés (étape 05).
- Étiquette de confiance toujours visible ; avertissement sur les douars à faible confiance.
- « Validé sur données, pas sur le terrain » affiché dans la barre latérale.
- Aucun score d'adéquation (M2) sur cette page.

## Questions ouvertes (à régler avec l'équipe)

1. **Niveaux d'isolement** (`config.js > levels`) : choix provisoire = `isolated_flag_winter` découpé à score 50, plus « À surveiller » dès score 15. À valider avec Soulaymane.
2. **Chiffre d'en-tête** : l'écart R1 (22,7 pts) = RAI classique − RAI temps hiver, douars haute confiance (docs/desk-validation.md). Il est expliqué dans la page Méthode ; la barre latérale affiche la population au-delà de 60 min.
3. **Décomposition du score** sur 100 : les composantes ne sont pas dans le contrat. Il faudrait une colonne par composante (bump mineur du schéma).
4. **Contours et équipements** : copiés pour l'instant dans `dashboard/data/` depuis le dossier `data/interim/` de Mohamed (non versionné). Idéalement, les ajouter au contrat `output/handoff/`.
6. **API** : l'API FastAPI (`api/`, `/api/v1/…`) est dans le dépôt mais demande PostGIS (docker compose). La page lit les CSV pour l'instant ; `/communes` et `/facilities` renvoient du GeoJSON utile pour les contours et les équipements.

## Page 2 : scénarios d'investissement (en place)

- Menu « Scénarios d'investissement ». Équipement (centres de santé / écoles), budget, seuil.
- Les 3 plans (efficace, équilibré, équité d'abord) côte à côte, présentés comme un compromis et non un classement.
- Avant → après pour le plan choisi, sites proposés (étoiles) et communes concernées sur la carte.
- Données : `r2_plans.csv`, `r2_sites.csv`, `school_plans.csv`, `school_sites.csv`. Le score `suitability` n'est jamais affiché.
- Pas de zone de couverture dessinée : la liste des douars couverts par site n'est pas dans le contrat (elle existe dans `chefchaouen_site_douar_times.parquet`, étape 05b). À ajouter au handoff si on veut la montrer.
- Carte : centres de santé, hôpitaux, écoles et collèges en icônes (dessinées dans `app.js`, aucune image externe).

## Page 3 : douars prioritaires (en place)

- Tableau des 792 douars : tri par colonne (clic sur l'en-tête), filtres commune / niveau / confiance, recherche.
- Clic sur une ligne : la carte vole jusqu'au douar (pin) et sa fiche s'ouvre.
- « Exporter CSV » : télécharge la liste filtrée (UTF-8, s'ouvre dans Excel).
- La fiche commune ouvre ce tableau filtré sur la commune.

## Page 4 : fiche de synthèse (en place)

- Une page pour un élu ou le jury : chiffres clés, mini-carte, communes prioritaires (ou douars les plus isolés pour une commune), 3 options d'investissement santé, hypothèses et limites.
- Périmètre : toute la province ou une commune (liste en haut).
- « Imprimer / PDF » : une page A4 propre (dans la fenêtre d'impression, choisir « Enregistrer au format PDF »).
- Le scénario affiché reprend les réglages santé de la page Scénarios (8 M MAD / 60 min par défaut).

## Page 5 : méthode & limites (en place)

- L'écart d'isolement (22,7 pts haute confiance, 29,9 pts tous douars), la chaîne de calcul, les poids et seuils du score (copiés de `config/parameters.yml`), la qualité de M1 par niveau de confiance, la sensibilité au seuil, la stabilité du classement, l'équité, les hypothèses et les limites.
- Données lues dans `output/tables/` (desk_*.csv, m1_cv_metrics.csv, m1_feature_importance.csv, feature_dictionary.csv). Section « 3 bis » : ce qui explique le temps d'accès (SHAP du modèle M1). Si les poids changent dans `config/parameters.yml`, les recopier dans `config.js > method`.
- Imprimable (Ctrl+P).

## Backend (API de Taha) — branché

Le dashboard utilise **l'API RifAccess** (`api/`, docker compose) quand elle répond, et **les fichiers `output/handoff/`** sinon. Le badge en bas de la barre latérale indique la source : « ● API RifAccess » ou « ● Fichiers ».

- Détection : `GET http://localhost:8000/api/v1/health` (réglage `api` dans `config.js`, délai 1,5 s).
- Avec l'API :
  - `/douars?limit=3500` : les 792 douars du pilote (temps SIG, score) **+ 2 225 douars des 7 autres provinces** (estimation M1 régionale, affichée comme telle, règle 4 de `docs/platform-handoff.md`). Bouton « Périmètre : Pilote / Région TTH ».
  - `/communes` (146 contours TTH + statistiques R1), `/facilities` (tous les équipements TTH), `/methodology` (poids, seuils, attributions de licences affichées dans la page Méthode).
  - `/scenarios` et `/scenarios/{plan_id}` : les 27 plans santé. Les plans écoles restent lus dans `output/handoff/` (non chargés dans PostGIS, cf. platform-handoff §3).
  - `POST /scenarios/solve` : bouton **« ⚙ Calcul en direct »** dans Scénarios (budget et seuil libres, option haute confiance). Si le serveur répond 503 (matrice 05b absente), un message l'explique et les plans précalculés restent affichés.
- Sans l'API : tout fonctionne comme avant à partir des fichiers.

Lancer l'API (côté plateforme) : `docker compose up -d`, puis `make db-load` (voir `docs/platform-handoff.md`). Pour le calcul en direct, `data/interim/chefchaouen_site_douar_times.parquet` doit être présent.

## Ajouts depuis les fichiers de travail de Mohamed (data/interim, non versionné)

- Détail 🚶 marche + 🚗 véhicule sous le temps santé dans la fiche village.
- Bouton de saison « ❄❄ Neige forte » : 84 040 habitants au-delà de 60 min (contre 52 980 en hiver modéré et 17 713 en été). Dans la barre latérale, la fiche de synthèse et la page Méthode.
- À demander à Soulaymane : ajouter ces colonnes au contrat `output/handoff/` pour que les 27 douars restants soient couverts.
