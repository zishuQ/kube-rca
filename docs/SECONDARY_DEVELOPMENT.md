# LightRAG Secondary Development Contract

The vendored LightRAG source is pinned to version `1.5.5` and commit
`22ea2d0cbfa2b7002aa118bd0bf1780a69d489bc`. Changes are applied only through
the numbered patches in `patches/lightrag/`; the extraction and reducer hooks
are public strategy methods, not private-method monkey patches.

The installed `cloud-native-lightrag` extension registers:

- `spacy_rules` extraction from `cloud_native_kg_rules`;
- `deterministic` description reduction;
- a fail-closed generation adapter that raises `LLM_DISABLED`;
- `/cloud-native/v1/capabilities` and `/cloud-native/v1/ready`.

Capabilities include the pinned source identity, strategy names, storage
backends, retrieval modes, graph readiness, and entity/relationship counts.
The API verifies this contract before constructing the LangGraph agent.

The normal LightRAG REST pipeline remains in use:

```text
POST /documents/texts
GET  /documents/track_status/{track_id}
POST /query/data
```

`/query/data` receives `hl_keywords` and `ll_keywords` from the shared
deterministic fallback. No generation endpoint is used by the application or
the corpus importer.

Before changing the vendored source, run:

```bash
uv run python scripts/verify_lightrag_vendor.py third_party/LightRAG \
  --expected "$(jq -r '.lightrag_vendor_sha256' versions.lock.json)"
docker compose build lightrag
```
