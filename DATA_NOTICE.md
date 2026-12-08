# Data notice

This repository is the **RifAccess** submission for the **Datathon
Data-Territoires 2026**. It is public so the jury can inspect, clone and run the
prototype.

## HCP data

Some source files were provided directly by the **Haut-Commissariat au Plan
(HCP)** for the Datathon. The raw HCP files are **not committed** to this
repository. Derived tables in `output/handoff/`, `output/tables/` and
`dashboard/data/` are provided **for jury evaluation only**. They must not be
redistributed or reused outside the Datathon without HCP permission.

The cleaned-data archive (`rifaccess_tth_cleaned_data.zip`) is **not published in
the GitHub release**. It is transmitted directly to the jury by email because it
contains sensitive HCP-derived layers.

## Other sources

OpenStreetMap / HOT (ODbL), Copernicus DEM, JRC CEMS-GLOFAS, MENPS, MSPS,
Healthsites and WorldPop are used under their respective licences. The exact
links and licences are in:

- `config/sources.json`
- `data/raw/MANIFEST.csv`
- `docs/data.md`
- `docs/data-verification.md`

## Code

The source code is provided for the Datathon evaluation. No reuse licence is
granted beyond reading, cloning and running the project for evaluation. Contact
the team for any other use.

## Integrity

The submission tag is `datathon-2026-submission`. Do not modify a released
artefact; open an issue or a pull request instead. The repository has no
published data archive; data is provided separately by email.
