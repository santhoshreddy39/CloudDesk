.DEFAULT_GOAL := help

ifeq ($(OS),Windows_NT)
PYTHON ?= .venv/Scripts/python.exe
else
PYTHON ?= .venv/bin/python
endif

.PHONY: help setup backend seed ingest test lint

help:
	@echo "setup    Install dependencies and create .env if missing"
	@echo "backend  Run the API on http://localhost:8000"
	@echo "seed     Load the demo data into the local database"
	@echo "ingest   Rebuild the knowledge article index"
	@echo "test     Run the offline test suite"
	@echo "lint     Run Ruff"

setup:
	uv sync --no-install-project
	$(PYTHON) -c "from pathlib import Path; source=Path('.env.example'); target=Path('.env'); target.write_bytes(source.read_bytes()) if not target.exists() else None"

backend:
	$(PYTHON) -m uvicorn app.main:app --app-dir backend --host 0.0.0.0 --port 8000

seed:
	$(PYTHON) scripts/seed.py

ingest:
	$(PYTHON) scripts/ingest.py

test:
	$(PYTHON) -m pytest -q

lint:
	$(PYTHON) -m ruff check .
