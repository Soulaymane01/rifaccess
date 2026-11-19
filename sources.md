# Sources de données

Vérification d'accès effectuée le 2026-11-18.

## Recensement (HCP)

| Source | URL | Accès | Maille | Contenu vérifié |
|---|---|---|---|---|
| Indicateurs RGPH 2024 (xlsx, 7,6 Mo) | https://www.hcp.ma/file/242671/ | Téléchargement direct | Commune (146 communes TTA + 4 arrondissements) | Population, âge, sexe, analphabétisme 10+/15+, niveau d'études, langues lues, chômage, activité, statut pro, handicap, scolarisation ; logement : électricité, eau, assainissement, type de logement. **Pas d'usage d'Internet ni d'équipement TIC.** Somme des communes TTA = 4 030 222 |
| CEE 2023/2024 par commune (xlsx) | https://www.hcp.ma/file/242672/ | Téléchargement direct | Commune | Nombre d'établissements économiques par commune |
| Population et ménages par douar TTA (xlsx) | https://www.hcp.ma/region-tanger/attachment/2814273/ | Téléchargement direct | Douar (~3 020 lignes) | Code douar, commune, type de douar (groupé/dispersé), ménages, population, sexe, grands groupes d'âge, état matrimonial. Pas de coordonnées |
| Note régionale RGPH 2024 TTA (PDF, 54 p.) | https://m.hcp.ma/file/244113 | Téléchargement direct | Région / province | **Usage d'Internet, téléphone mobile, ordinateur** : par province (p. 23-25) et, au niveau régional, par sexe × milieu, âge, niveau d'études (p. 49-50) → base de l'estimation petits domaines |
| Plateforme RGPH 2024 (Superset) | https://resultats2024.rgphapps.ma | API publique `/api/v1/chart/{id}/data/` sans authentification | Commune | Mêmes thèmes que le xlsx + **distance moyenne des logements à la route goudronnée (km)** par commune. Pas d'indicateur TIC |

## Limites administratives

| Source | URL | Accès | Maille | Remarque |
|---|---|---|---|---|
| HDX COD-AB Maroc | https://data.humdata.org/dataset/cod-ab-mar | API CKAN (le site renvoie 202 aux robots) | **Région + province seulement** (admin2, 69 unités) | Pas de communes |
| GADM 4.1 niveau 4 | https://geodata.ucdavis.edu/gadm/gadm4.1/json/gadm41_MAR_4.json.zip | Téléchargement direct | Commune (1 515 au national) | **Découpage ancien (16 régions)** : pas d'Ouezzane ni de M'diq-Fnideq, nombre de communes ≠ 146 → appariement à refaire |
| geoBoundaries | https://www.geoboundaries.org | API | ADM1-ADM2 seulement | Pas de communes |
| **OSM admin_level=8 (retenu)** | https://download.geofabrik.de/africa/morocco-latest.osm.pbf | Extraction GDAL (`ogr2ogr`, couche multipolygons) | Commune | **146 communes TTA, 8 provinces actuelles, 100 % de la surface régionale (16 157 km²)**. Pas de code HCP (`ref`) → appariement par nom : 140/146 automatiques (≥ 85), 6 à corriger dans `crosswalks/` (Sebt Azzinate, Ain Lahsan, Souk L'qolla, Sahel, Rissana Chamalia/Janoubia). Licence ODbL. Extrait : `data/interim/osm_communes_tta.gpkg` |

## Connectivité

| Source | URL | Accès | Remarque |
|---|---|---|---|
| Ookla Open Data | s3://ookla-open-data (HTTPS : https://ookla-open-data.s3.amazonaws.com) | Public, sans compte | Mobile et fixe, 2025 T1-T4 et 2026 T1-T3 disponibles ; fichier mondial ~380 Mo par trimestre. Licence CC BY-NC-SA |
| OpenCellID | https://opencellid.org | **Jeton gratuit requis** (inscription) | Fichier MCC 604. Licence CC BY-SA |
| ANRT enquête TIC | https://www.anrt.ma/observatoires/enquete-annuelle-marche-des-tic | Web | Benchmark national |
| Giga | https://maps.giga.global | Web | Couche optionnelle écoles |

## Routes et services

| Source | URL | Accès | Remarque |
|---|---|---|---|
| OSM Maroc (Geofabrik) | https://download.geofabrik.de/africa/morocco-latest.osm.pbf | Téléchargement direct, 245 Mo | Mis à jour quotidiennement |

## Relief et population

| Source | URL | Accès | Remarque |
|---|---|---|---|
| Copernicus DEM GLO-30 | https://copernicus-dem-30m.s3.amazonaws.com | Public (tuiles COG 1°, ex. `N35_00_W006_00`, ~35 Mo) | Préférer AWS à spacedata.copernicus.eu (inaccessible au test) |
| WorldPop R2025A 100 m contraint | https://data.worldpop.org/GIS/Population/Global_2015_2030/R2025A/2024/MAR/v1/100m/constrained/mar_pop_2024_CN_100m_R2025A_v1.tif | Téléchargement direct, ~20 Mo | Années 2024 et 2025 disponibles |
| GHSL GHS-POP / SMOD | https://human-settlement.emergency.copernicus.eu/download.php | Téléchargement direct par tuile | |
| Meta HRSL | s3://dataforgood-fb-data/hrsl-cogs/ | Public (COG mondial) | Pas de jeu Maroc sur HDX |
| Kontur Population | https://geodata-eu-central-1-kontur-public.s3.amazonaws.com/kontur_datasets/kontur_population_MA_20220630.gpkg.gz | Téléchargement direct | Alternative hexagonale 400 m |
| Google Open Buildings | https://sites.research.google/gr/open-buildings/ | — | **Ne couvre pas TTA** (0 tuile) |

---

## Sources complémentaires (revue architecture, 2026-11-18)

Vérifiées pendant la rédaction de `rifaccess-system-architecture.md`. Les URLs des jeux de données officiels ont été ouvertes ; la couverture spatiale et la présence de coordonnées restent à vérifier au téléchargement.

### Établissements sanitaires et scolaires

| Source | URL | Accès | Maille | Remarque |
|---|---|---|---|---|
| Liste des hôpitaux 2025 (MSPS) | https://data.gov.ma/data/fr/dataset/la-liste-des-hopitaux | XLSX | Province / région | Mise à jour fin 2025 ; coordonnées non garanties |
| ESSP 2025 (MSPS) | https://data.gov.ma/data/fr/dataset/repartition-des-etablissements-de-soins-de-sante-primaire-par-categorie-2020 | XLSX | Commune / catégorie | Établissements de soins de santé primaire |
| Écoles primaires (MENPS, juillet 2026) | https://data.gov.ma/data/fr/dataset/liste-des-etablissements-publics-primaire | XLSX | Commune | Coordonnées non garanties |
| Collèges (MENPS, juillet 2026) | https://data.gov.ma/data/fr/dataset/liste-de-etablissements-publics-collegial | XLSX | Commune | |
| Qualifiant (MENPS, juillet 2026) | https://data.gov.ma/data/fr/dataset/liste-des-etablissements-publics-qualifiants | XLSX | Commune | |
| Healthsites Maroc (HDX) | https://data.humdata.org/dataset/morocco-healthsites | CSV | Point | Coordonnées disponibles ; couverture à vérifier |
| HOT health facilities Maroc | https://data.humdata.org/dataset/hotosm_mar_health_facilities | Vector | Point | OSM ; couverture à vérifier |
| HOT education facilities Maroc | https://data.humdata.org/dataset/hotosm_mar_education_facilities | Vector | Point | OSM ; couverture à vérifier |
| Giga school mapping | https://giga.global/improving-school-location-accuracy-for-connectivity-gigas-validation-approach/ | Web / API | Point | Couverture Maroc à vérifier |

### Bâti, peuplement et occupation du sol

| Source | URL | Accès | Maille | Remarque |
|---|---|---|---|---|
| Overture Maps buildings | https://docs.overturemaps.org/guides/buildings/ | GeoParquet | Bâtiment | Combine OSM, Google et Microsoft ; vérifier la couverture TTA |
| Microsoft GlobalMLBuildingFootprints | https://planetarycomputer.microsoft.com/dataset/ms-buildings | Parquet / GeoJSON | Bâtiment | ODbL |
| World Settlement Footprint 2019 | https://geoservice.dlr.de/web/datasets/wsf | Téléchargement | 10 m | Détection des grappes bâties |
| ESA WorldCover | https://esa-worldcover.org | Téléchargement | 10 m | Friction et occupation du sol |
| Dynamic World | https://dynamicworld.app | API / GEE | 10 m | Optionnel |

### Climat, relief et risques

| Source | URL | Accès | Maille | Remarque |
|---|---|---|---|---|
| CHIRPS | https://www.chc.ucsb.edu/data/chirps | Téléchargement | 5 km | Pluviométrie |
| ERA5-Land | https://cds.climate.copernicus.eu | API | 9 km | Température, neige |
| NASA POWER | https://power.larc.nasa.gov | API | Point | Alternative légère |
| MODIS MOD10A2 | https://nsidc.org/data/mod10a2 | Téléchargement | 500 m, 8 j | Neige ; trous nuageux |
| HydroSHEDS | https://www.hydrosheds.org | Téléchargement | Vector / raster | Cours d'eau |
| WDPA | https://www.protectedplanet.net | Téléchargement | Polygone | Aires protégées |
| JRC Global Flood Hazard | https://data.jrc.ec.europa.eu | Téléchargement | Raster | Risque d'inondation |
| SRTM | https://www.earthdata.nasa.gov | Téléchargement | 30 m | Repli DEM |
| ALOS AW3D30 | https://www.eorc.jaxa.jp/ALOS/en/dataset/aw3d30/aw3d30_e.htm | Téléchargement | 30 m | Repli DEM |

### Validation

| Source | URL | Accès | Maille | Remarque |
|---|---|---|---|---|
| Distance moyenne des logements à la route goudronnée | https://resultats2024.rgphapps.ma | API Superset | Commune | Validation externe des distances à la route |
| Scolarisation RGPH 2024 | https://www.hcp.ma/file/242671/ | XLSX | Commune | Validation externe des gaps scolaires |
