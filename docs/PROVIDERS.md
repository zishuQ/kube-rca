# Provider Gateway

The application Provider Gateway owns the Rewrite, Planner, Grader, Answer and
Summary roles. Each role has an allowlisted ordered target list and each
provider has an explicit `/v1` base URL, timeout and retry budget. API keys are
resolved from environment variables and are never returned by the catalog.

LightRAG is not a Provider Gateway generation client. It receives only the
embedding binding and model settings below:

```text
EMBEDDING_BINDING=ollama
EMBEDDING_MODEL=qwen3-embedding:0.6b
EMBEDDING_BINDING_HOST=http://host.docker.internal:11435
EMBEDDING_DIM=1024
```

Windows Ollama must bind only `127.0.0.1:11434`. Compose's host-network
`embedding-bridge` forwards that loopback endpoint as `172.17.0.1:11435` on
Docker's private gateway; the Windows LAN interface does not expose either port.

Configure provider credentials in `.env`, then inspect the redacted catalog at
`GET /api/v1/providers`. A provider probe checks only the selected model list;
diagnosis calls use the role fallback order and record bounded model traces.

The optional reranker is application-side and cannot change LightRAG storage
or trigger generation. If no Provider Gateway target is configured, answers use
the citation-validated extractive fallback and explicitly mark degradation.
