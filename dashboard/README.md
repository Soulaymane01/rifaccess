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
