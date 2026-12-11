UV ?= uv
# `uv run python` selects the environment interpreter on Windows, Linux, and macOS.
# Override PYTHON (for example, `make PYTHON=python verify`) only when you deliberately
# manage the environment yourself.
PYTHON ?= $(UV) run python
# This intentionally avoids installing the project's ML/runtime dependency set.  It has only
# the packages needed to import the CLI/API surface and validate recorded evidence.
SMOKE_PYTHON ?= $(UV) run --no-project --with typer==0.27.2 --with pydantic==2.13.5 --with pydantic-settings==2.15.0 --with pyyaml==6.0.3 --with httpx==0.28.1 --with fastapi==0.142.1 --with "psycopg[binary]==3.3.6" --with sqlglot==30.20.0 python

.PHONY: setup setup-env models migrate seed health ingest index bootstrap verify smoke eval train-embed serve mcp test test-unit test-integration all db-up db-down

setup-env:
	$(UV) sync --group dev

models:
	ollama pull qwen3:4b
	ollama pull qwen2.5:3b-instruct
	$(PYTHON) scripts/download_models.py

setup: setup-env
	$(PYTHON) scripts/detect_hardware.py > reports/raw/00_hardware.json
	docker compose up -d
	$(PYTHON) scripts/wait_for_db.py

migrate:
	$(PYTHON) -m nusalens.warehouse.migrations.runner

seed:
	$(PYTHON) -m nusalens.warehouse.seed

db-up:
	docker compose up -d

db-down:
	docker compose down

health:
	$(PYTHON) -m nusalens.cli health

ingest:
	$(PYTHON) -m nusalens.cli data ingest

index:
	$(PYTHON) -m nusalens.retrieval.chunker
	$(PYTHON) -m nusalens.retrieval.embed_chunks

bootstrap: setup models migrate ingest seed index health

eval:
	$(PYTHON) scripts/phase5_eval.py

train-embed:
	$(PYTHON) training/train_embed.py

serve:
	$(PYTHON) -m nusalens.cli serve

mcp:
	$(PYTHON) -m nusalens.mcp_server.main --transport stdio

test:
	$(PYTHON) -m pytest -m "not integration" -v

test-unit:
	$(PYTHON) -m pytest -m "not integration and not safe_integration" -v

test-integration:
	$(PYTHON) scripts/preflight_runtime.py
	$(PYTHON) -m pytest -m safe_integration -v
	$(PYTHON) -m pytest -m integration -v

verify:
	$(PYTHON) scripts/verify_evaluation.py

# No Docker, Ollama, model, dataset, benchmark, or artifact writes.  The first invocation may
# download the small pinned Python dependencies if they are absent from uv's cache.
smoke:
	$(SMOKE_PYTHON) scripts/offline_smoke.py

all: bootstrap verify test
