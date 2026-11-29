SHELL := /bin/bash

.PHONY: help data data-list data-check env test lint clean dashboard rag-api rag-eval rag-reload school-validation capacity-pressure engineering-evidence

help:
	@echo "RifAccess — make targets"
	@echo "  make data        Download the core datasets"
	@echo "  make data-list   List every source in the manifest"
	@echo "  make data-check  Verify that the core files exist"
	@echo "  make env         Install Python dependencies"
	@echo "  make test        Run the tests"
	@echo "  make lint        Run ruff"
	@echo "  make school-validation  Check school times against HCP distance"
	@echo "  make capacity-pressure  Rebuild the capacity-pressure diagnostic"
	@echo "  make engineering-evidence  Rebuild model/algorithm comparisons"

data:
	python3 scripts/download_data.py --tier core

data-list:
	python3 scripts/download_data.py --list

data-check:
	python3 scripts/check_data.py

env:
	python3 -m pip install -r requirements.txt

test:
	.venv/bin/pytest -q

lint:
	ruff check .

school-validation:
	.venv/bin/python pipelines/16_school_validation.py

capacity-pressure:
	.venv/bin/python pipelines/17_capacity_pressure.py

engineering-evidence:
	.venv/bin/python pipelines/18_engineering_evidence.py

clean:
	rm -rf __pycache__ .pytest_cache .ruff_cache

db-up:
	docker compose up -d

db-down:
	docker compose down

db-load:
	.venv/bin/python scripts/01_load_postgis.py

db-check:
	.venv/bin/python scripts/01_load_postgis.py --check

db-reload:
	.venv/bin/python scripts/01_load_postgis.py

m1-regional:
	.venv/bin/python scripts/14_m1_regional_predict.py

api-build:
	docker compose build api

api-up:
	docker compose up -d

api-dev:
	.venv/bin/uvicorn api.main:app --reload --port 8000




DASHBOARD_PORT ?= 5175

dashboard:
	@echo "RifAccess dashboard: http://localhost:$(DASHBOARD_PORT)/dashboard/"
	python3 -m http.server $(DASHBOARD_PORT)


RAG_PORT ?= 8001

rag-api:
	PYTHONPATH=src:. .venv/bin/python -m uvicorn api.rag_main:app --host 0.0.0.0 --port $(RAG_PORT)

rag-eval:
	.venv/bin/python scripts/eval_rag.py --url http://localhost:$(RAG_PORT)

rag-reload:
	curl -fsS -X POST http://localhost:$(RAG_PORT)/api/v1/rag/reload
