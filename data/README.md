# `data/` — conventions

```
data/
├── raw/          immutable downloads; git-ignored except MANIFEST.csv
├── interim/      cleaned, joined and intermediate layers; git-ignored
├── processed/    analysis-ready tables and rasters; git-ignored
└── external/     third-party extracts and manual files; git-ignored
```

## Rules

1. **Never edit `data/raw/`.** It is the source of truth. Write cleaned outputs to `interim/` or `processed/`.
2. **Every download is in the manifest.** `data/raw/MANIFEST.csv` records URL, size, SHA-256, licence and status.
3. **Every file has a source.** If a file cannot be traced to `config/sources.json` or a documented manual step, it does not belong here.
4. **Heavy files stay out of git.** PBF, GeoTIFF, GeoPackage, Parquet and ZIP are ignored.
5. **Naming.** Lowercase, underscores, source and date where useful:
   `douars_tta_rgph2024.xlsx`, `hospitals_2025.xlsx`, `tth_communes.gpkg`.
6. **CRS.** Store in EPSG:4326; compute in EPSG:32630.

## Download and check

```bash
make data          # download the core set
make data-check    # verify 26/26 files
python3 scripts/download_data.py --list
python3 scripts/download_data.py --only hcp_douars,osm_maroc_pbf
```

## Prepare the first tables

```bash
.venv/bin/python scripts/prepare_hcp.py
```

Outputs:

- `data/interim/hcp_douars.csv`
- `data/interim/osm/tth_communes.gpkg`
- `output/tables/hcp_douars_by_province.csv`
- `output/maps/tth_communes.png`
- `output/maps/tth_facilities.png`

See `docs/data.md` for the inventory and the first findings.
