# Cloud Native LightRAG Diagnoser

面向 Kubernetes 官方中英文文档的可解释 Agentic RAG。系统接收中文或英文问题、日志、YAML 和 Events，返回带引用的诊断、操作步骤、验证/回滚条件以及答案级 Evidence Graph。

## Runtime

```text
PostgreSQL (cloud_diag)   application tables, pg_search BM25, agent events
PostgreSQL (lightrag)     LightRAG KV and document status
Qdrant                    chunk/entity/relationship vectors
Neo4j                     native LightRAG knowledge graph
Windows Ollama            qwen3-embedding:0.6b, 1024 dimensions only
Provider Gateway           rewrite, hyde, planner, grader, answer, summary roles
```

The deterministic `cloud_native_kg_rules` package combines spaCy EntityRuler,
Kubernetes terminology and structured rules. It emits the fixed entity types
`resource_kind`, `resource_name`, `namespace`, `component`,
`diagnostic_signal`, `configuration`, `command`, and `concept`, and the fixed
relations `RESOURCE_IS_KIND`, `RESOURCE_IN_NAMESPACE`, `HAS_CONFIGURATION`,
`EMITS_SIGNAL`, `AFFECTS`, `REQUIRES`, and `RESOLVED_BY`.

LightRAG is configured with `LIGHTRAG_KG_EXTRACTOR=spacy_rules`,
`LIGHTRAG_DESCRIPTION_REDUCER=deterministic`, and
`LIGHTRAG_GENERATION_ENABLED=false`. The server has a fail-closed adapter: an
unexpected generation call raises `LLM_DISABLED`. The application uses only
`/query/data` and always supplies deterministic high- and low-level keywords.

## Start

Copy `.env.example` to `.env` and set every required secret. The default
Compose network uses service names for the three databases. Configure Windows
Ollama to listen only on `127.0.0.1:11434`; the host-network
`embedding-bridge` service forwards that endpoint only as
`172.17.0.1:11436` on Docker's private interface.

```powershell
[Environment]::SetEnvironmentVariable("OLLAMA_HOST", "127.0.0.1:11434", "User")
```

Restart Ollama after changing the user environment variable.

```bash
docker compose up -d --wait
docker compose exec api alembic upgrade head
```

Default Compose publishes the Web UI only on the loopback address
`127.0.0.1:9091`. PostgreSQL, Qdrant, Neo4j, LightRAG, and the API stay on the
internal Compose network (`expose` only). Nginx injects `CLOUD_DIAG_API_KEY`
on the Web→API hop; that is a service credential, not browser-user
authentication. Shared multi-user access is not supported in this deployment
mode.

The API is exposed through `http://127.0.0.1:9091`. `/health` reports each
dependency; `/ready` is fail-closed until the native graph has non-zero entity
and relationship counts. Import the corpus before admitting diagnosis traffic.

## Corpus rebuild

The repository contains verified raw and normalized files plus a provenance
manifest. A fresh deployment is intentionally rebuilt from that manifest:

```bash
python verify_corpus.py
uv run python scripts/import_official_corpus.py \
  --database-url "$CLOUD_DIAG_DATABASE_URL" \
  --lightrag-url "$LIGHTRAG_BASE_URL" --wait
uv run python scripts/show_progress.py \
  --database-url "$CLOUD_DIAG_DATABASE_URL" \
  --lightrag-url "$LIGHTRAG_BASE_URL"
```

The importer verifies both file hashes, persists immutable source/version and
section provenance in PostgreSQL, submits the normal LightRAG chunk/status
pipeline, and waits for every track to finish. Re-running it is idempotent by
source version and file source. Changing the embedding model or dimension
requires a new Qdrant volume and a full rebuild.

## API

External request and response shapes are unchanged. The main endpoints are:

```text
POST /api/v1/diagnoses
POST /api/v1/diagnoses/stream
GET  /api/v1/diagnosis-runs/{run_id}/events
GET  /api/v1/diagnosis-runs/{run_id}/result
POST /api/v1/ingest
GET  /health
GET  /ready
```

Fast retrieval always fuses PostgreSQL BM25 with LightRAG `mix`. Deep retrieval
can perform bounded `local`, `global`, `hybrid`, `mix`, or `naive` actions; a
backend error is recorded as an error and never reported as a successful
fallback. The grader considers facet coverage, independent sources, native
entities/relations, and citation support before stopping the loop.

## Development

Python 3.11-3.13 and Node.js 20+ are supported. Install with `uv sync` and
run the checks below:

```bash
uv run pytest -q
uv run ruff check src scripts packages extensions tests
uv run mypy
cd web && npm ci && npm run typecheck && npm run build
```

No application data is stored in the repository. PostgreSQL, Qdrant, Neo4j,
and the LightRAG runtime upload volume are independent named volumes; source
uploads are only parser artifacts and can be regenerated from the corpus.
