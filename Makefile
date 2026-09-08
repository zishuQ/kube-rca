.PHONY: install test lint typecheck verify-lightrag web-install web-build run compose-up compose-down eval

install:
	python -m pip install -e '.[dev]'

test:
	pytest -q

lint:
	ruff check src tests scripts extensions

typecheck:
	mypy

verify-lightrag:
	python scripts/verify_lightrag_vendor.py third_party/LightRAG --expected 3f857e80eb6afa800152dff23d8bd373cebe03e173b75c07a4aab23d4b93d845
	patch --dry-run --batch --fuzz=0 -d third_party/LightRAG -p1 < patches/lightrag/0001-api-extension-entrypoints.patch
	patch --dry-run --batch --fuzz=0 -d third_party/LightRAG -p1 < patches/lightrag/0003-native-kg-strategy-hooks.patch

web-install:
	cd web && npm install --no-audit --no-fund

web-build:
	cd web && npm run build

run:
	uvicorn cloud_diag.main:create_app --factory --reload --host 127.0.0.1 --port 8000

compose-up:
	docker compose up --build

compose-down:
	docker compose down

eval:
	cloud-diag-eval eval/datasets/cloud_native_sample.jsonl eval/predictions.jsonl
