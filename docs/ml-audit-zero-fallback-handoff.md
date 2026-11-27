# Audit & Guide de Mise à Jour ML — Suppression des Fallbacks & Données Propres (Geo → ML)

**Destinataire :** ML Lead / ML Engineer  
**Émetteur :** Geo & Data Lead  
**Contexte :** Nettoyage strict des pipelines géospatiaux (`pipelines/02_boundaries.py` → `05c_constraints_and_official_schools.py`) selon la règle **« Zéro fallback, zéro donnée factice (dummy data), et ciblage strict par province »**.

---

## 1. Ce qui a changé côté Geo (`data/interim/`)

Tous les anciens fichiers `data/interim/` générés avec des fallbacks ou coordonnées synthétiques ont été purgés et régénérés :

1. **Douars (`data/interim/douars_geolocated.parquet` & `.geojson`) :**
   * **Suppression de `commune_interior_fallback` :** Aucun douar ne reçoit plus de point aléatoire (`np.random.RandomState`) autour du centroïde communal.
   * **Intégration de `XY_Douars_Tanger Assilah (2) (1).xlsx` (strictement Tanger-Assilah) :** `149 / 149` douars de Tanger-Assilah ont désormais leurs coordonnées officielles HCP (`confidence = "high"`, `geolocation_method = "hcp_official_xy"`), sans aucune généralisation aux autres provinces.
   * **Chefchaouen :** `580 / 792` douars localisés (`454 high`, `126 medium`), et **`212` douars `unlocated`** conservés dans l'inventaire avec `lat = NaN`, `lon = NaN`, `geometry = None`, `confidence = "unlocated"`.
   * **Région TTH (3 017 douars) :** `1 939` localisés, `1 078` `unlocated` (`geometry = None`).
2. **Établissements (`data/interim/facilities_tth.parquet` & `.geojson`) :**
   * **Suppression de `official_commune_village` et `official_commune_centroid` :** Sur `1 502` établissements TTH, `1 282` sont localisés et `220` restent `unlocated` (`geometry = None`, `confidence = 0.0`). Le GeoJSON ne contient que les `1 282` localisés.
3. **Accès Stage 05 (`data/interim/douars_access_chefchaouen.parquet`, `.csv`, `communes_access_chefchaouen.csv`) :**
   * Calculé uniquement sur les `580` douars localisés ; les `212` douars `unlocated` sont conservés dans la table avec `time_*_min = NaN`, `e2sfca_* = NaN`, `isolation_score_* = NaN`, `rai_* = <NA>`, et `reason_codes_winter = "unlocated_no_coordinates"`.
   * Suppression de `fallback=500.0 / 600.0` dans `sample_dem_grid` et de `.fillna(median())` sur `share_under_15` / `share_60_plus`.
4. **Matrice Site × Douar (`data/interim/chefchaouen_site_douar_times.parquet`) :**
   * Calculée uniquement sur les `580` douars localisés : `523 × 580 = 303 340` lignes (les `212` `unlocated` sont exclus).
5. **Écoles officielles MENPS & Accès (`primary_schools_official_chefchaouen.csv`, `douars_access_chefchaouen_official_schools.parquet`) :**
   * **Suppression de `commune_centre_osm_place` et `commune_polygon_point` :** Sur `151` écoles officielles, `132 high`, `10 medium` et **`9 unlocated`** (`lat/lon = NaN`).
   * Temps d'accès calculés pour les `580` douars localisés (`212` conservés à `NaN`).

---

## 2. Scripts Python `.py` appartenant au rôle ML à modifier & ré-exécuter

> [!IMPORTANT]
> **Pourquoi vos scripts actuels vont planter ou produire des biais sans modification :**
> Vos pipelines ML appellent `douars.geometry.x`, `fac.geometry.x`, `cKDTree(...)`, `astype(int)` sur les rangs/flags, ou entraînent LightGBM sur `time_health_centre_winter_moderate_min` en supposant **0 géométrie nulle** et **0 `NaN`**. Sur les nouvelles tables propres (`geometry = None` et `NaN` pour les entités non localisées), il faut **filtrer explicitement les lignes localisées** (`geometry.notna()`, `confidence != "unlocated"`, `notna()`).

| Fichier `.py` | Lignes concernées | Problème / Justification | Modification requise |
|---|---|---|---|
| `src/rifaccess/index.py` | L59, L71, L74, L83 | `add_eari()` cast `eari_rank.astype(int)` et `service_bundle`, qui lèvent `IntCastingNaNError` sur les 212 douars `unlocated` (`NaN`) ; `fillna(0.0)` / `fillna(median())` masquent les `NaN`. | Calculer `add_eari` et `add_access_burden` uniquement sur les lignes où les temps d'accès sont finis (`notna()`), et laisser les colonnes EARI/ABI à `NaN` (ou `Int64` nullable) pour les douars `unlocated`. |
| `pipelines/06_features.py` | L50–63, L80–120, L149, L166 | `gpd.points_from_xy(df["lon"], df["lat"])` et `cKDTree(coords)` plantent sur les `212` douars avec `lat/lon = NaN`. L149 utilise `conf_low` et L166 compte `low_confidence` (`"low"` n'existe plus, remplacé par `"unlocated"`). | Filtrer `df[df["lat"].notna() & df["lon"].notna()]` pour `add_spatial_context`, remplacer `conf_low` / `geo_commune_interior_fallback` / `"low"` par `"unlocated"` (ou exclure les `unlocated` du feature store modélisable), puis ré-exécuter Stage 06. |
| `pipelines/07_m1.py` | L67–71, L74–83, L103–120, L286 | `CONFIDENCE` référence `conf_low` et `geo_commune_interior_fallback` (désormais vides). `TARGET` est `NaN` sur 212 lignes → `mean_absolute_error` / LightGBM crash. Le modèle M1 actuel a été entraîné sur des temps calculés à partir de 212 fausses coordonnées. | Filtrer `df[df[TARGET].notna()]` avant CV/entraînement, mettre à jour la liste `CONFIDENCE` (`conf_high`, `conf_medium`, `geo_osm_*`), adapter L286 (`unlocated`), puis ré-entraîner M1. |
| `pipelines/08_desk_validation.py` | L45, L48–69, L94–119 | `CONFIDENCE` contient `"low"` (remplacé par `"unlocated"`). Les métriques et corrélations planteraient ou seraient faussées sur les `NaN`. | Filtrer les lignes valides (`y_true_winter_health_min.notna()`), remplacer `"low"` par `"unlocated"` (comptage uniquement dans le résumé, pas dans MAE/RAI), puis ré-exécuter Stage 08. |
| `pipelines/09_sites.py` | L147–168 | Lit `douars_geolocated.parquet` (`douars.geometry.x`) et `facilities_tth.parquet` sans `.geometry.notna()`. Le grille actuelle de `523` sites (`candidate_sites_chefchaouen.parquet`) utilise la population autour des 212 faux points et les anciens fallbacks de centres de santé. | Filtrer `douars[douars.geometry.notna()]` et `facilities[facilities.geometry.notna()]` avant `cKDTree`, puis ré-exécuter Stage 09. |
| `pipelines/10_m2_suitability.py` | L100–139 | Lit `facilities_tth.parquet` (`hc.geometry.x`) et `douars_geolocated.parquet` (`douars.geometry.x`) sans `.geometry.notna()`. `output/tables/m2_suitability_sites.csv` actuel a été scoré sur ces anciennes données. | Filtrer `.geometry.notna()` sur `hc` et `douars` avant `cKDTree` et entraînement LightGBM, puis ré-exécuter Stage 10. |
| `pipelines/11_optimize.py` | L80–97 | `demand` (`douars_access_chefchaouen.parquet`) contient 212 lignes `unlocated` avec `NaN` → `add_eari()` et `solve_mclp()` ne peuvent pas optimiser sur des douars sans temps d'accès. | Filtrer `demand = demand[demand["time_health_centre_winter_moderate_min"].notna()]` avant `add_eari()` et `solve_mclp()`, puis ré-exécuter Stage 11. |
| `pipelines/12_sensitivity.py` | L72–94, L115+ | Même dépendance que Stage 11 (`douars_access_chefchaouen.parquet` + `add_eari` + `chefchaouen_site_douar_times.parquet`). | Filtrer `demand` aux douars localisés (`notna()`) avant les scénarios de sensibilité, puis ré-exécuter Stage 12. |
| `pipelines/14_school_siting.py` | L129–154 | Lit `facilities_tth.parquet` (`schools.geometry.x` plante sur `geometry = None`) et `douars_access_chefchaouen.parquet` (contient 212 `NaN`). Utilise `douars_access_chefchaouen_official_schools.parquet` et `primary_schools_official_chefchaouen.csv` qui ont aussi des lignes `unlocated` à `NaN`. | Filtrer `.geometry.notna()` sur les écoles/structures, `lat.notna() & lon.notna()` sur les 151 écoles officielles (`142` localisées), et `time_*_min.notna()` sur `demand` (`580` douars localisés), puis ré-exécuter Stage 14. |
| `pipelines/15_index_spike.py` | L65–120, L409 | Appelle `add_eari`, `add_access_burden`, cast `rank_old`/`rank_eari` `.astype(int)`, joint `chefchaouen_site_douar_times.parquet`, et L409 itère sur `("high", "medium", "low")` (`"low"` n'existe plus). Crash sur `NaN` des 212 douars non localisés. | Filtrer `df` sur les douars localisés (`time_health_centre_winter_moderate_min.notna()`), remplacer `"low"` par `"unlocated"` à L409, et **utiliser `rifaccess.cartography.render_project_map`** pour ses 5 cartes géographiques (voir §4), puis ré-exécuter Stage 15. |
| `pipelines/13_handoff.py` | L47–140 | Cast `.astype(int)` sur `isolated_flag_winter`, `rai_*`, `eari_top20`, `equity_intersection`, `isolation_rank` (lève `IntCastingNaNError` sur `NaN`) ; `commune_view` produit `NaN` via `np.average(..., weights=p)` si une commune contient un douar `unlocated`. | Utiliser le type nullable `"Int64"` (ou vider les champs d'accès pour `unlocated` en CSV), calculer `commune_view` uniquement sur les douars localisés tout en indiquant `douars_unlocated`, puis ré-exécuter Stage 13. |
| `scripts/14_m1_regional_predict.py` | L70–135 | `d_m.geometry.x` et `cKDTree(coords)` plantent sur les `1 078` douars TTH avec `geometry = None`. Liste `conf_low` et `geo_commune_interior_fallback` (L106–115, L134–135), et ne connaît pas encore `hcp_official_xy` (Tanger-Assilah). | Filtrer `d_m[d_m.geometry.notna()]` pour les features spatiales et l'inférence M1 (garder les `unlocated` à `NaN`), mettre à jour les flags `conf_*` / `geo_*` (inclure `geo_hcp_official_xy`), puis ré-exécuter. |
| `scripts/verify_data_bundle.py` | L34–49, L101 | **L101 :** teste `set(counts) == {"high", "medium", "low"}` (lève `FAIL` sur les nouvelles données car `"low"` a été remplacé par `"unlocated"`). **L34–49 :** `metrics()` calcule sur `df` sans filtrer `time_*.notna()`, produisant `NaN` sur Chefchaouen. | Mettre à jour L101 pour valider `{"high", "medium", "unlocated"}` et filtrer `df[df[TARGET].notna()]` dans `metrics()`. |
| `scripts/make_index_report.py` | L104, L282 | Référence `"low"` dans la palette de confiance (`colors = {"high": TEAL, "medium": AMBER, "low": RED}`) et `order = ["high", "medium", "low"]`. | Mettre à jour `"low"` → `"unlocated"` (ou exclure les non localisés selon l'objectif du graphique) avant de régénérer le rapport HTML. |

> [!NOTE]
> **Note de synchronisation pour Taha (Platform / API / Tests) :**
> Comme `confidence` vaut désormais `"high" | "medium" | "unlocated"` (au lieu de `"low"`) et que `lat`/`lon`/`geometry` sont `NaN`/`None` pour les entités non localisées, pensez à synchroniser également côté Platform :
> - `api/routers/douars.py` (L28) et `api/schemas/douar.py` (L57) : documenter/accepter `"unlocated"` et `lat/lon` optionnels (`float | None`).
> - `scripts/01_load_postgis.py` : gérer les géométries nulles lors de l'import `to_postgis`.
> - `tests/test_api.py` (L98) et `tests/test_postgis.py` (L82) : remplacer `"low"` par `"unlocated"` dans les assertions.

---

## 3. Fichiers de sortie ML à purger et régénérer (`output/`, `data/interim/`, `models/`)

Tous les fichiers suivants ont été produits à partir des anciennes données (avec fallbacks et 212 coordonnées aléatoires) et doivent être **régénérés par le ML Engineer** :

### A. Dans `data/interim/` (fichiers intermédiaires ML)
* `features_chefchaouen.parquet` (Stage 06)
* `r1_m1_chefchaouen.parquet` (Stage 07)
* `candidate_sites_chefchaouen.parquet` & `.csv` (Stage 09)
* `candidate_sites_chefchaouen_scored.parquet` (Stage 10)
* `school_sites_chefchaouen_scored.parquet` (Stage 14)

### B. Dans `output/tables/` (tables ML & évaluation)
* **M1 :** `m1_cv_metrics.csv`, `m1_feature_importance.csv`, `m1_predictions.csv`, `m1_predictions_tth.csv`
* **Desk validation :** `desk_validation_summary.json`, `desk_outliers.csv`, `desk_equity.csv`, `desk_hcp_correlation.csv`, `desk_m1_by_confidence.csv`, `desk_rai_by_confidence.csv`, `desk_rank_stability.csv`, `desk_threshold_sensitivity.csv`
* **M2 & R2 Santé :** `m2_suitability_sites.csv`, `m2_suitability_cv.csv`, `m2_suitability_importance.csv`, `r2_plans.csv`, `r2_sites.csv`, `r2_sensitivity.csv`, `r2_sensitivity_summary.csv`, `r2_capacity_pressure.csv`, `health_capacity_pressure.csv`, `capacity_pressure_summary.json`
* **Siting Écoles :** `school_plans.csv`, `school_sites.csv`, `school_sites_scored.csv`, `school_m2_cv.csv`, `school_m2_importance.csv`, `school_access_validation.csv`, `school_access_validation_summary.json`
* **Index Spike (EARI) :** `index_equity_groups.csv`, `index_r2_equity_comparison.csv`, `index_spike_douars.csv`, `index_spike_summary.json`, `index_spike_top_movers.csv`, `index_top20_changes.csv`

### C. Dans `output/maps/` (11 visuels ML)
> Note : les 5 cartes Geo (`tth_communes`, `tth_facilities`, `pilot_chefchaouen_douars`, `pilot_chefchaouen_cost_surface`, `pilot_chefchaouen_access`) ont déjà été régénérées côté Geo en PNG 300 dpi + SVG. Les 11 visuels ci-dessous appartiennent au périmètre ML :

**1. 9 cartes géographiques (DOIVENT respecter les 8 normes cartographiques via `src/rifaccess/cartography.py`) :**
* `m2_candidate_sites.png` + `.svg` (Stage 09)
* `m2_suitability.png` + `.svg` (Stage 10)
* `r2_plans.png` + `.svg` (Stage 11)
* `school_siting.png` + `.svg` (Stage 14)
* `index_old.png` + `.svg`, `index_eari.png` + `.svg`, `index_difference.png` + `.svg`, `index_service_bundle.png` + `.svg`, `index_equity_groups.png` + `.svg` (Stage 15)

**2. 2 graphiques statistiques (non cartographiques) :**
* `m1_validation.png` (Stage 07)
* `desk_validation.png` (Stage 08)

### D. Dans `output/handoff/` (contrat API / Frontend — Stage 13)
* `r1_villages.csv`
* `r1_communes.csv`
* `r2_plans.csv`
* `r2_sites.csv`
* `school_plans.csv`
* `school_sites.csv`
* `manifest.json`

### E. Dans `models/`
* `models/m1_village_access/` (`model.txt`, `features.json`, `metrics.json`, `regional_metrics.json`, `CARD.md`)
* `models/m2_site_suitability/` (`model.txt`, `features.json`, `metrics.json`, `CARD.md`)
* `models/school_site_suitability/` (`model.txt`, `features.json`, `metrics.json`, `CARD.md`)

---

## 4. Normes cartographiques obligatoires pour les 9 cartes géographiques ML (`src/rifaccess/cartography.py`)

Un module cartographique réutilisable **[`src/rifaccess/cartography.py`](../src/rifaccess/cartography.py)** a été créé pour unifier toutes les cartes du projet. Pour vos 9 cartes géographiques (`09_sites.py`, `10_m2_suitability.py`, `11_optimize.py`, `14_school_siting.py`, `15_index_spike.py`), importez `render_project_map(...)` et `discrete_cmap_and_norm(...)` afin de respecter automatiquement les 8 règles exigées :
1. **Projection & cadrage :** reprojection et vérification `.crs` en `EPSG:32630` (`UTM 30N`), `set_aspect("equal")`, cadrage serré sur la zone d'étude.
2. **Éléments obligatoires en français :** titre exprimant le message principal (15 pt gras), sous-titre (indicateur, seuils, scénario, unité), légende avec titre/unités/effectifs par classe, barre d'échelle métrique (km), flèche du Nord, pied de page (sources, date, projection).
3. **Couleurs :** palettes accessibles aux daltoniens (`Okabe-Ito`, `viridis`, `cividis`, `YlGnBu`, `YlOrBr` — jamais rouge-vert seul ni `jet`), 4 à 7 classes explicites, même échelle pour les cartes comparées (`index_old` vs `index_eari`).
4. **Hiérarchie & contexte :** relief ombré discret (`alpha=0.40`), routes principales OSM en gris, limites communales fines puis provinciales épaisses, données au premier plan (pas de 3D ni d'ombres portées).
5. **Export :** PNG **300 dpi** + **SVG vectoriel**, fond blanc, `bbox_inches="tight"`.

---

## 5. Ordre de ré-exécution recommandé (Synchronisation ML ↔ Geo)

1. Mettre à jour `src/rifaccess/index.py` et les scripts `06`, `07`, `08`, `09`, `10`.
2. Exécuter **Stages `06` → `07` → `08` → `09` → `10`**.
3. **Point de synchronisation avec Geo :** Si les coordonnées des sites candidats dans `output/tables/m2_suitability_sites.csv` changent après Stage `09`/`10`, prévenir le Geo Lead pour qu'il relance `05b_site_matrix.py` et `05c_constraints_and_official_schools.py` (~2 min) sur la nouvelle grille candidate.
4. Exécuter **Stages `11` → `12` → `14` → `15` → `13`** et `scripts/14_m1_regional_predict.py`.
5. Vérifier le bundle et prévenir Taha (Platform) de recharger `output/handoff/` en PostGIS (`make db-reload`).
