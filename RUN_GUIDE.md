# RifAccess — guide de lancement et de démonstration

**Dernière mise à jour :** 8 décembre 2026.
**Public :** jury, organisateurs, nouvelle personne dans l’équipe.
**But :** lancer le projet, vérifier qu’il fonctionne, et faire une démonstration de 5 à 10 minutes sans connaissance préalable du code.

> **Version courte pour le jury :** Docker → ouvrir `http://localhost:5175/` → suivre le script de démo ci-dessous.
> Le dashboard fonctionne même si l’API ou le RAG est indisponible : il bascule sur les fichiers de données versionnés.

---

## 0. Jury quick start — 3 commandes

```bash
docker compose up -d --build
docker compose ps
docker compose exec api python scripts/01_load_postgis.py
```

Puis ouvrez **http://localhost:5175/**.

Si `postgis` n’est pas encore `healthy`, attendez quelques secondes et relancez la dernière commande. Le chargement PostGIS est **une seule fois**. Le dashboard peut fonctionner sans API (service arrêté) grâce aux fichiers ; dans la stack Docker, chargez PostGIS avant la démo pour éviter que l’API ne renvoie une base vide.

---

## 1. Ce que vous allez voir

RifAccess est un outil d’aide à la décision pour le placement des services ruraux dans les **8 provinces de Tanger-Tétouan-Al Hoceima** :

- **3 017 douars**, dont **1 939 localisés** et **1 078 sans coordonnées** (comptés, jamais inventés) ;
- **129 communes rurales**, **1 382 463 habitants** ;
- **101 810 personnes** à plus de 60 min d’un centre de santé en hiver ;
- **30 235 enfants** à plus de 30 min d’une école primaire ;
- **216 plans santé + 216 plans école** précalculés ;
- un dashboard, une carte, une liste prioritaire, une fiche de synthèse imprimable, un solveur de scénarios, un assistant RAG et une PWA installable/hors ligne.

**Message central :** la distance n’est pas l’accès. Le projet mesure le temps réel (marche + route + saison) et rend explicite le choix **efficacité vs équité**.

Les chiffres officiels, avec leur source, sont dans [`docs/canonical-numbers.md`](docs/canonical-numbers.md).
Le rapport méthodologique détaillé porte sur le **pilote Chefchaouen** ; le dashboard couvre les **8 provinces**. Les deux périmètres sont expliqués dans le même document.

---

## 2. Prérequis

### Option recommandée : Docker

- Docker Engine ou Docker Desktop, avec Docker Compose v2 (`docker compose version`).
- Environnement 8 Go d’espace libre et 4 Go de RAM disponibles.
- Une connexion internet pour le premier build, les tuiles de carte et les polices.
- Les ports **5175**, **8000**, **8001** et **5433** libres.

### Option frontend seul

- Node.js **20.9 ou plus** (`node -v`).
- Le dépôt : `git clone https://github.com/Soulaymane01/rifaccess.git && cd rifaccess`.
- npm.
- Aucun backend n’est nécessaire pour consulter le dashboard, la carte, la liste, les scénarios précalculés, la fiche et la méthode.

### Option backend local sans Docker

- Python **3.11** et un environnement `.venv` avec `requirements.txt`.
- PostGIS accessible sur le port 5433.
- Ollama uniquement pour les réponses LLM de l’assistant ; sans Ollama, l’assistant reste utilisable en mode déterministe.

**Windows :** les commandes Docker sont identiques dans PowerShell. `curl` peut être remplacé par l’ouverture de l’URL dans le navigateur.

---

## 3. Lancement A — pile complète Docker (recommandé pour le jury)

Depuis la racine du dépôt :

```bash
docker compose up -d --build
docker compose ps
```

Attendez que `postgis` soit **healthy** et que `api`, `rag` et `frontend` soient démarrés. Le premier build peut prendre **5 à 15 minutes** selon la machine et le réseau ; les suivants sont plus rapides.

Vérifiez les services :

```bash
curl -fsS http://localhost:8000/api/v1/health
curl -fsS http://localhost:8001/api/v1/health
```

Chargez les données PostGIS **une seule fois** (si les tables sont vides) :

```bash
docker compose exec api python scripts/01_load_postgis.py
docker compose exec api python scripts/01_load_postgis.py --check
```

Puis ouvrez :

| Service | URL |
|---|---|
| **Dashboard / démo** | **http://localhost:5175/** |
| API Swagger | http://localhost:8000/docs |
| RAG Swagger | http://localhost:8001/docs |
| Santé API | http://localhost:8000/api/v1/health |
| Santé RAG | http://localhost:8001/api/v1/health |
| PostGIS | `localhost:5433` (base `rifaccess`, utilisateur `rifaccess`) |

> **Important :** le dashboard peut fonctionner **sans API** (service arrêté), grâce au fallback fichiers. Dans la stack Docker, l’API est démarrée : chargez PostGIS avant la démo pour qu’elle ne renvoie pas une base vide. Le chargement est aussi nécessaire pour le solveur de scénarios en direct.

> **Clone minimal :** si `data/interim/` n’est pas présent, le script saute les couches intermédiaires et charge ce qui est disponible dans `output/handoff/`. Le dashboard reste utilisable via les fichiers ; pour une démo API complète, utilisez le snapshot de données fourni avec le projet.

### Alternative développeur : `make`

Si un environnement Python `.venv` est déjà installé sur la machine :

```bash
make db-load
make db-check
```

Le guide ne suppose pas que `make` soit installé : la commande `docker compose exec api ...` ci-dessus fonctionne sans `make`.

### Assistant RAG / Ollama (optionnel)

Le service `rag` interroge Ollama sur la machine hôte. Pour les réponses LLM :

```bash
ollama serve
ollama pull qwen2.5-coder:7b
```

Sans Ollama, le service RAG peut rester disponible en mode dégradé/déterministe ; les calculs SQL restent la source des chiffres. L’assistant n’est pas nécessaire pour la démonstration du dashboard.

---

## 4. Lancement B — frontend seul (le plus rapide)

Pour une revue du produit sans Docker :

```bash
cd dashboard
npm ci
npm run dev
```

Ouvrez **http://localhost:5175/**.

`npm run dev` copie d’abord les données depuis `../output` et `dashboard/data` vers `public/data/`. Le dashboard, la carte, la liste, la fiche, la méthode et les scénarios **précalculés** fonctionnent sans API. L’assistant et le solveur en direct affichent leur état indisponible.

Pour un build de production local :

```bash
cd dashboard
npm ci
npm run typecheck
npm run build
npm start
```

`npm start` sert le dossier `out/` sur **http://localhost:5175/** et active la PWA.

---

## 5. Vérification en 60 secondes

1. **Dashboard** (`/`) : les 6 KPI s’affichent, dont **101 810** personnes à plus de 60 min et **30 235** enfants à plus de 30 min.
2. **Douars** (`/douars/`) : **1 939** lignes ; la recherche et les filtres fonctionnent.
3. **Carte** (`/carte/`) : la carte s’affiche ; une recherche de douar ouvre sa fiche.
4. **Scénarios** (`/scenarios/`) : 3 plans santé s’affichent pour Chefchaouen.
5. **Fiche** (`/brief/`) : 6 KPI et le bouton **Imprimer / PDF**.
6. **Méthode** (`/method/`) : les sections et les tableaux se chargent.
7. **Assistant** (`/assistant/`) : l’état « En ligne » apparaît ; sinon, le dashboard reste utilisable.

Si l’un de ces points échoue, voir la section **Dépannage** plus bas.

---

## 6. Script de démonstration — 5 minutes

### 0:00–0:45 — Le constat (Dashboard)

Ouvrez `/`.

Dire :

> « Dans les 8 provinces TTH, 3 017 douars, 1 939 localisés. **101 810 personnes** sont à plus de 60 minutes d’un centre de santé en hiver, et **30 235 enfants** à plus de 30 minutes d’une école. La distance à vol d’oiseau ne dit pas l’accès. »

Montrer les KPI, puis le badge **API PostGIS** ou **Fichiers handoff** (les deux sont normaux).

### 0:45–1:45 — Un douar réel (Liste + carte)

1. Ouvrez **Douars prioritaires**.
2. Cherchez `Bni Mansour` (commune) ou un nom de douar.
3. Cliquez sur une ligne : la fiche complète s’ouvre (temps, EARI, services, vulnérabilité).
4. Cliquez sur **Ouvrir sur la carte**.

Sur la carte :

5. Dans la fiche **Lieu**, cliquez sur **Santé** (ou **Hôpital**) dans **Trajet réel**.
6. Le tracé marche + véhicule apparaît ; les temps et le véhicule sont visibles.

Message : « On ne trace pas une ligne droite : on marche jusqu’à la route, puis on roule. La saison change le temps. »

### 1:45–3:15 — Le choix d’investissement (Scénarios)

1. Ouvrez **Scénarios d’investissement**.
2. Gardez **Chefchaouen**, **Centre de santé**, **8 M MAD**, **60 min**.
3. Montrez les 3 plans : **Efficient**, **Balanced**, **Equity-first**.
4. Ouvrez le plan **Equity-first** : il atteint moins de monde au total mais plus de personnes en double désavantage.
5. Ouvrez l’onglet **Sites** : les sites sont des options, pas des ordres de construction.

Chiffres à utiliser (pilote Chefchaouen, sélectionné par défaut) :

| Plan | Personnes atteintes | Groupe équité |
|---|---:|---:|
| Efficient | 9 198 | 928 |
| Equity-first | 4 969 | **1 462** |

Puis précisez :

> « À l’échelle TTH, le même arbitrage donne 28 087 personnes pour le plan efficace et 14 251 pour le plan équité, avec 4 591 personnes du groupe équité. Le choix reste le même : plus de monde, ou les plus vulnérables d’abord. »

### 3:15–4:00 — La restitution décideur (Fiche de synthèse)

1. Ouvrez **Fiche de synthèse**.
2. Choisissez **Toute la région TTH**, puis une province ou une commune.
3. Montrez les 6 KPI, la carte EARI et les plans.
4. Cliquez sur **Imprimer / PDF** : la mise en page A4 masque les contrôles.

Message : « Le dashboard n’est pas seulement un écran : il produit une fiche de synthèse et des CSV pour le décideur. »

### 4:00–4:45 — L’assistant (optionnel)

Ouvrez **Assistant** et posez :

> « Combien de douars sont à plus de 60 min d’un centre de santé en hiver ? »

Réponse attendue : **101 810 personnes**, **1 078 douars non localisés** signalés séparément, avec les sources PostGIS. Si le RAG est indisponible, passez directement à la PWA et dites que l’assistant est un bonus, pas le cœur de la démo.

### 4:45–5:00 — La PWA (optionnel)

Sur Chrome desktop, utilisez le bandeau **Installer** ou le menu du navigateur. Sur téléphone, il faut **HTTPS** (ou `localhost` sur desktop) ; en HTTP LAN, l’installation n’est pas proposée.

### Installer la PWA (optionnel)

| Plateforme | Comment faire |
|---|---|
| Chrome / Edge desktop | Icône d’installation dans la barre d’adresse, ou bandeau **Installer** |
| Android Chrome | Bandeau **Installer** ou menu ⋮ → **Installer l’application** |
| iPhone / iPad Safari | Partager → **Sur l’écran d’accueil** |
| Téléphone en LAN | Doit être servi en **HTTPS** ; `http://192.168.x.x` n’est pas un contexte sécurisé |

Pour tester le hors ligne : ouvrez d’abord les pages voulues, puis DevTools → Network → **Offline** (ou mode avion), rechargez `/brief/` ou `/carte/`. Une URL inconnue affiche la page **« Vous êtes hors ligne »**. Le fond satellite/terrain externe n’est pas garanti hors ligne ; les couches locales et les données le sont.

---

## 7. Version 10 minutes / pitch

Utilisez l’outline du [`docs/final-report.md`](docs/final-report.md) section 9, en remplaçant le cadrage « pilote » par :

1. **Hook TTH** : 101 810 personnes >60 min.
2. **Problème** : la distance n’est pas l’accès ; 1 078 douars sans coordonnées sont exclus des taux, pas cachés.
3. **Méthode** : marche Tobler + routes OSM + saisons + EARI + M1/M2.
4. **Preuve** : validation spatiale, intervalles, sensibilité ; le pilote Chefchaouen sert de validation détaillée.
5. **Décision** : 8 M/60, efficacité vs équité ; les sites sont des options.
6. **Produit** : dashboard, carte, liste, fiche, scénarios, API, assistant, PWA.
7. **Passage à l’échelle** : 8 provinces, 216+216 plans, 133 tests backend, PWA hors ligne.
8. **Limites** : pas de validation terrain, capacité/foncier manquants, coût 4 M assumption.
9. **Ask** : trois données manquantes + un terrain pilote pour passer de la priorisation à la construction.

Phrase de clôture :

> « Le trade-off est robuste ; les coordonnées sont un scénario, pas une certitude. »

---

## 8. Ce qui fonctionne sans backend

| Fonction | Sans API (service arrêté) | Avec pile complète |
|---|---|---|
| Dashboard, liste, fiche, méthode | ✅ fichiers versionnés | ✅ |
| Carte, itinéraires, couches locales | ✅ (tuiles externes = internet) | ✅ |
| Scénarios précalculés | ✅ CSV handoff | ✅ |
| Solveur de scénarios en direct | ❌ | ✅ |
| Assistant RAG | ❌ (état hors ligne) | ✅ (LLM optionnel) |
| PWA installable / hors ligne | ✅ en build de production | ✅ |

Le dashboard est volontairement résilient : si l’API est **arrêtée**, il continue avec les fichiers. Si l’API est démarrée mais que PostGIS est vide, chargez les données (section 3) avant la démo. C’est un argument de démo, pas un bug.

---

## 9. Tests et vérifications

### Frontend

```bash
cd dashboard
npm run typecheck
npm run build
```

Attendu : `typecheck` sans erreur, build terminé, puis `postbuild` injecte le service worker dans `out/sw.js`.

### Backend (si `.venv` est installé)

```bash
.venv/bin/pytest -q
```

Attendu au dernier audit : **133 passed, 1 skipped**. Le test ignoré est le test 503 « matrice absente » : la matrice est présente, donc il est normalement sauté.

### Vérifications déjà réalisées sur ce dépôt

- 7 routes testées, 0 erreur console/page ;
- mobile 390×844, 360×800 et 844×390, 0 débordement ;
- Axe 4.10.3 : **0 violation** sur les 7 routes en desktop et mobile ;
- Chrome : **0 erreur d’installabilité PWA** ;
- hors ligne : 7 routes, scénarios, méthode, fallback ;
- PWA : ~10 Mo de précache, `public/data/maps/` (577 Mo) volontairement exclu.

---

## 10. Dépannage

| Symptôme | Cause probable | Solution |
|---|---|---|
| `Cannot connect to the Docker daemon` | Docker n’est pas démarré | Lancer Docker Desktop / `sudo systemctl start docker`, puis `docker compose up -d --build` |
| Port 5175 déjà utilisé | Un autre serveur tourne | Arrêter l’autre processus (`lsof -i :5175`, ou `netstat -ano | findstr :5175` sous Windows). Ne changez pas le port sans mettre à jour CORS. |
| Page blanche / erreur de build | Build incomplet | `docker compose logs frontend`, puis `docker compose build --no-cache frontend` |
| API `database: disconnected` | PostGIS pas prêt | `docker compose ps`, `docker compose logs postgis` ; attendre `healthy` |
| API connectée mais tableaux vides | Données PostGIS non chargées | `docker compose exec api python scripts/01_load_postgis.py`, puis `--check` |
| Dashboard affiche « Fichiers handoff » | API indisponible ou non chargée | C’est le fallback normal ; charger PostGIS si vous voulez l’API |
| Scénarios en direct indisponibles | API/DB ou matrice manquante | Utiliser les plans précalculés ; vérifier `docker compose logs api` |
| Assistant « Hors ligne » / « Dégradé » | RAG arrêté ou Ollama absent | `docker compose logs rag` ; lancer Ollama + `ollama pull qwen2.5-coder:7b` ; sinon continuer sans assistant |
| Carte vide / tuiles manquantes | Pas d’internet ou tuiles bloquées | Se connecter ; les couches locales restent visibles |
| PWA non proposée | HTTP non sécurisé | Utiliser `http://localhost` sur desktop, ou servir en HTTPS pour un téléphone |
| `npm run dev` ne trouve pas les données | `../output/handoff` absent | Vérifier le dépôt complet ; `npm run sync-data` |
| `make` introuvable | Windows / environnement minimal | Utiliser les commandes `docker compose exec api ...` de ce guide |
| Ancienne version affichée | Cache PWA / ancien build | Fermer/rouvrir l’app, vider les données du site, ou reconstruire |

### Réinitialiser

```bash
# Arrêt simple (conserve la base)
docker compose down

# Repartir de zéro : SUPPRIME la base PostGIS locale
docker compose down -v
docker compose up -d --build
docker compose exec api python scripts/01_load_postgis.py
```

---

## 11. Ports et identifiants

| Élément | Valeur |
|---|---|
| Dashboard | `http://localhost:5175/` |
| API FastAPI | `http://localhost:8000` |
| Swagger API | `http://localhost:8000/docs` |
| RAG | `http://localhost:8001` |
| Swagger RAG | `http://localhost:8001/docs` |
| PostGIS | `localhost:5433` |
| Base / utilisateur | `rifaccess` / `rifaccess` |
| Mot de passe par défaut | `rifaccess` (démo uniquement) |

Aucun secret réel n’est nécessaire pour la démo. Pour un déploiement réel, changer le mot de passe via `POSTGRES_PASSWORD` et ne pas exposer PostGIS publiquement.

---

## 12. Limites à annoncer

- **Validation desk uniquement** : pas de visites terrain ni d’entretiens.
- **1 078 douars sans coordonnées** (458 303 personnes) : exclus des taux principaux, jamais imputés.
- **Capacité, foncier et domaines forestiers** : non modélisés ; le diagnostic de pression est relatif.
- **Coût de 4 M MAD par centre** : hypothèse, et le portefeuille est sensible à ce chiffre.
- **Sites = options**, pas des coordonnées de construction.
- **Fond satellite/terrain** : nécessite internet ; la PWA garde les couches locales et les données.
- **Assistant** : dépend d’Ollama pour le LLM ; les chiffres viennent des outils SQL, pas du LLM.

---

## 13. Où aller ensuite

| Besoin | Document |
|---|---|
| Chiffres officiels et pièges à éviter | [`docs/canonical-numbers.md`](docs/canonical-numbers.md) |
| Dashboard, routes, PWA, données | [`dashboard/README.md`](dashboard/README.md) |
| Rapport méthodologique pilote Chefchaouen | [`docs/final-report.md`](docs/final-report.md) |
| Rapport système complet | [`docs/system-report.md`](docs/system-report.md) |
| Passage à l’échelle TTH | [`docs/tth-ml-scaleup.md`](docs/tth-ml-scaleup.md) |
| Contrat dashboard/API | [`docs/platform-handoff.md`](docs/platform-handoff.md) |
| RAG : API, outils, limites | [`docs/rag-backend.md`](docs/rag-backend.md) |
| Index de toute la documentation | [`docs/README.md`](docs/README.md) |

---

**Une phrase pour le jury :**
*RifAccess ne prétend pas savoir où construire à coup sûr ; il montre combien de personnes sont hors d’atteinte, ce que chaque million achète, et à qui il profite. C’est cela, l’aide à la décision.*
