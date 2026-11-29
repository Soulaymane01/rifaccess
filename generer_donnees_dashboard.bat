@echo off
title RifAccess - mise a jour des donnees
cd /d "%~dp0"
if "%~1"=="run" goto run
echo.
echo  ===== RifAccess : mise a jour des donnees =====
echo  Regeneration des fichiers du dashboard : sites candidats (511) et itineraires Trajet
echo  NE FERME PAS cette fenetre. Journal : mise_a_jour_donnees_log.txt
echo.
call "%~f0" run > "%~dp0mise_a_jour_donnees_log.txt" 2>&1
type "%~dp0mise_a_jour_donnees_log.txt"
echo.
echo  ------------------------------------------------------------
echo  Journal enregistre dans mise_a_jour_donnees_log.txt (Claude peut le lire).
pause
exit /b

:run
echo [%date% %time%] Debut

echo.
echo --- Regeneration de dashboard/data (sites candidats, itineraires, temps par saison) ---
if not exist "dashboard\data\_ancien_523" mkdir "dashboard\data\_ancien_523"
copy /Y "dashboard\data\candidate_sites.csv" "dashboard\data\_ancien_523\" >nul
copy /Y "dashboard\data\site_reach.json" "dashboard\data\_ancien_523\" >nul
for %%f in (season_times.csv health_legs.csv health_severe.csv severe_summary.json facilities.geojson) do copy /Y "dashboard\data\%%f" "dashboard\data\_ancien_523\" >nul
echo Sauvegarde des anciens fichiers dans dashboard\data\_ancien_523

python -c "import geopandas, pyarrow, scipy" >nul 2>&1
if not errorlevel 1 (
  echo Python local trouve, lancement du script...
  python dashboard\scripts\make_site_reach.py
  if errorlevel 1 goto check
  python dashboard\scripts\make_routes.py
  if errorlevel 1 goto check
  python dashboard\scripts\make_season_layers.py
  if errorlevel 1 goto check
  python dashboard\scripts\make_facilities_layer.py
  goto check
)
echo Python local sans geopandas : passage par l'image Docker rifaccess-api...
docker info >nul 2>&1
if errorlevel 1 (
  echo ERREUR : Docker ne repond pas. Ouvre Docker Desktop, attends "Engine running", puis relance ce fichier.
  exit /b 1
)
docker run --rm -v "%cd%:/repo" -w /repo rifaccess-api python dashboard/scripts/make_site_reach.py
if errorlevel 1 goto check
docker run --rm -v "%cd%:/repo" -w /repo rifaccess-api python dashboard/scripts/make_routes.py
if errorlevel 1 goto check
docker run --rm -v "%cd%:/repo" -w /repo rifaccess-api python dashboard/scripts/make_season_layers.py
if errorlevel 1 goto check
docker run --rm -v "%cd%:/repo" -w /repo rifaccess-api python dashboard/scripts/make_facilities_layer.py

:check
if errorlevel 1 (
  echo ERREUR pendant la regeneration. Les anciens fichiers sont dans dashboard\data\_ancien_523
  exit /b 1
)
echo.
echo ===== TERMINE =====
echo [%date% %time%] Fin
exit /b 0
