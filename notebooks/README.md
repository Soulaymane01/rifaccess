# `notebooks/` — exploration only

Notebooks are for looking, not for production. The pipeline scripts in `pipelines/` are the source of truth.

Naming:

```
YYYY-MM-DD_author_topic.ipynb
```

Rules:

- Do not write cleaned data from a notebook. Write it in a pipeline script.
- Do not hard-code paths or thresholds. Read `config/parameters.yml`.
- If a notebook produces a result, move the logic to a script and link the notebook in the PR.
- Keep outputs small; large maps belong in `output/maps/`.
