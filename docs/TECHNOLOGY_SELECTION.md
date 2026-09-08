# Technology Selection

This deployment targets a single Docker Compose/WSL2 host and deliberately
starts from an empty index. Each system owns one kind of state:

| State | Backend | Contract |
| --- | --- | --- |
| Sources, versions, sections, runs, claims, citations, evaluations | PostgreSQL `cloud_diag` | SQLAlchemy 2 async Core and Alembic |
| BM25 | PostgreSQL `pg_search` | Tantivy-backed `bm25` index on `sections` |
| LangGraph checkpoints | PostgreSQL `agentic` schema | `AsyncPostgresSaver` |
| LightRAG KV and document status | PostgreSQL `lightrag` | `PGKVStorage`, `PGDocStatusStorage` |
| Chunk, entity and relationship vectors | Qdrant | `QdrantVectorDBStorage`, 1024 dimensions |
| Native graph | Neo4j | `Neo4JStorage` |
| Embedding | Windows Ollama | `qwen3-embedding:0.6b` only |

The three database images and all named volumes are pinned in
`docker-compose.yml`. The application role owns only `cloud_diag`; the
LightRAG role owns only `lightrag`. The checkpoint schema is separate from
business tables while sharing the same PostgreSQL database connection.

## Knowledge graph

`packages/cloud_native_kg_rules` is the single versioned rule implementation.
It uses spaCy EntityRuler and deterministic Kubernetes YAML/log/command rules.
The pinned LightRAG source exposes public extraction and reducer strategy hooks;
the extension registers the package functions during startup. The ordinary
LightRAG chunk, recovery, document-status, merge, vector, graph and provenance
pipeline remains authoritative.

Descriptions are normalized, deduplicated, sorted and capped at eight entries
and 2048 characters. A deterministic omission marker is persisted when data is
discarded. Every node and edge carries the original chunk and file source ids.

## Retrieval and readiness

The fast path fuses pg_search BM25 and LightRAG `mix`. The deep LangGraph path
can choose all five LightRAG modes and uses a deterministic/Provider Gateway
grader to check missing facets, source coverage, graph coverage and citations.
Readiness fails when PostgreSQL, Qdrant, Neo4j, embedding, Provider Gateway,
or native graph statistics are unavailable. Retrieval errors are explicit and
cannot be disguised as a naive success.
