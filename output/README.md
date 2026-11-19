# `output/` — generated results

```
output/
├── maps/      PNG/SVG maps for review and the report
├── tables/    CSV tables for the report
└── reports/   one-page briefs, PDF exports
```

Generated files are git-ignored, except the two verification maps:

- `maps/tth_communes.png`
- `maps/tth_facilities.png`

Regenerate them with:

```bash
.venv/bin/python scripts/prepare_hcp.py
```

Do not edit generated files by hand. Change the script and rerun.
