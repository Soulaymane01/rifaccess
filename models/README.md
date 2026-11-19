# `models/` — model artifacts

Model binaries are git-ignored. Each model must have a small companion card.

```
models/
├── m1_village_access/
│   ├── model.txt          # LightGBM model
│   ├── features.json      # ordered feature list
│   ├── metrics.json       # MAE, AUPRC, calibration
│   └── CARD.md            # purpose, limits, training data
└── m2_site_suitability/
    └── ...
```

Rules:

- The model card is mandatory. A model without limitations is not shippable.
- The feature list is versioned; a feature change is a model change.
- Metrics are computed by `pipelines/10_validate.py`, not copied by hand.
- The random seed is in `config/parameters.yml`.
- Do not commit a model trained on data that is not in the manifest.
