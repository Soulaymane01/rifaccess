# Tests

Run:

```bash
make test
# or
.venv/bin/pytest -q
```

The first tests are smoke tests:

- `config/parameters.yml` loads and the isolation weights sum to 1.
- `data/raw/MANIFEST.csv` exists.
- The 146-commune layer exists.
- The clean douar table has 3,017 rows.

Add a test when a pipeline stage becomes real. A stage without a test is a notebook with a command-line interface.
