#!/usr/bin/env python3
"""Reduce a verified LightRAG source tree to this deployment's runtime contract."""

from __future__ import annotations

import argparse
from pathlib import Path

_KG_INIT = '''STORAGE_IMPLEMENTATIONS = {
    "KV_STORAGE": {
        "implementations": ["PGKVStorage"],
        "required_methods": ["get_by_id", "upsert"],
    },
    "GRAPH_STORAGE": {
        "implementations": ["Neo4JStorage"],
        "required_methods": ["upsert_node", "upsert_edge"],
    },
    "VECTOR_STORAGE": {
        "implementations": ["QdrantVectorDBStorage"],
        "required_methods": ["query", "upsert"],
    },
    "DOC_STATUS_STORAGE": {
        "implementations": ["PGDocStatusStorage"],
        "required_methods": ["get_docs_by_status"],
    },
}

STORAGE_ENV_REQUIREMENTS: dict[str, list[str]] = {
    "PGKVStorage": ["POSTGRES_USER", "POSTGRES_PASSWORD", "POSTGRES_DATABASE"],
    "PGDocStatusStorage": [
        "POSTGRES_USER",
        "POSTGRES_PASSWORD",
        "POSTGRES_DATABASE",
    ],
    "QdrantVectorDBStorage": ["QDRANT_URL"],
    "Neo4JStorage": ["NEO4J_URI", "NEO4J_USERNAME", "NEO4J_PASSWORD"],
}

STORAGES = {
    "PGKVStorage": ".kg.postgres_impl",
    "PGDocStatusStorage": ".kg.postgres_impl",
    "QdrantVectorDBStorage": ".kg.qdrant_impl",
    "Neo4JStorage": ".kg.neo4j_impl",
}


def verify_storage_implementation(storage_type: str, storage_name: str) -> None:
    if storage_type not in STORAGE_IMPLEMENTATIONS:
        raise ValueError(f"Unknown storage type: {storage_type}")
    storage_info = STORAGE_IMPLEMENTATIONS[storage_type]
    if storage_name not in storage_info["implementations"]:
        compatible = ", ".join(storage_info["implementations"])
        raise ValueError(
            f"Storage implementation '{storage_name}' is not compatible with "
            f"{storage_type}. Compatible implementations are: {compatible}"
        )
'''

_FACTORY = '''"""Runtime-only storage backend factory for the cloud-native deployment."""

from __future__ import annotations

import importlib
from typing import Any, Callable

from lightrag.kg import STORAGES


def get_storage_class(storage_name: str) -> Callable[..., Any]:
    try:
        import_path = STORAGES[storage_name]
    except KeyError as exc:
        raise ValueError(f"Unsupported cloud-native storage backend: {storage_name}") from exc
    module = importlib.import_module(import_path, package="lightrag")
    return getattr(module, storage_name)
'''

_REMOVED_BACKENDS = (
    "lightrag/kg/faiss_impl.py",
    "lightrag/kg/json_doc_status_impl.py",
    "lightrag/kg/json_kv_impl.py",
    "lightrag/kg/nano_vector_db_impl.py",
    "lightrag/kg/networkx_impl.py",
)

_REMOVED_TOOLS = (
    "lightrag/tools/README_CLEAN_LLM_QUERY_CACHE.md",
    "lightrag/tools/README_KG_INTEGRITY_REPAIR.md",
    "lightrag/tools/README_MIGRATE_LLM_CACHE.md",
    "lightrag/tools/README_REBUILD_VDB.md",
    "lightrag/tools/check_initialization.py",
    "lightrag/tools/clean_llm_query_cache.py",
    "lightrag/tools/download_cache.py",
    "lightrag/tools/hash_password.py",
    "lightrag/tools/kg_integrity_repair.py",
    "lightrag/tools/migrate_llm_cache.py",
    "lightrag/tools/prepare_qdrant_legacy_data.py",
    "lightrag/tools/rebuild_vdb.py",
)


def _remove_between(text: str, start: str, end: str) -> str:
    start_index = text.find(start)
    if start_index < 0:
        raise RuntimeError(f"LightRAG runtime prune start marker missing: {start!r}")
    end_index = text.find(end, start_index)
    if end_index < 0:
        raise RuntimeError(f"LightRAG runtime prune end marker missing: {end!r}")
    return text[:start_index] + end + text[end_index + len(end) :]


def _replace_exact(text: str, old: str, new: str, *, count: int = 1) -> str:
    actual = text.count(old)
    if actual != count:
        raise RuntimeError(
            f"Expected {count} occurrences of {old!r} while pruning LightRAG, found {actual}"
        )
    return text.replace(old, new)


def prepare(root: Path) -> None:
    if not (root / "lightrag/lightrag.py").is_file():
        raise RuntimeError(f"Not a LightRAG source tree: {root}")

    routes_path = root / "lightrag/api/routers/document_routes.py"
    routes = routes_path.read_text(encoding="utf-8")
    routes = _replace_exact(routes, "import sqlite3\n", "")
    routes = _replace_exact(routes, "import tempfile\n", "")
    routes = _replace_exact(routes, "    get_pinyin_sort_key,\n", "")
    routes = _remove_between(
        routes,
        "\ndef _scan_spool_base_dir(",
        "\ndef _enforce_texts_per_request(",
    )
    routes = _remove_between(
        routes,
        "\ndef _resolve_scan_job_store(",
        "\nasync def background_delete_documents(",
    )
    routes = _remove_between(
        routes,
        '\n    @router.post(\n        "/scan",',
        '\n    @router.get(\n        "/source_conflicts",',
    )
    routes_path.write_text(routes, encoding="utf-8")

    (root / "lightrag/kg/__init__.py").write_text(_KG_INIT, encoding="utf-8")
    (root / "lightrag/kg/factory.py").write_text(_FACTORY, encoding="utf-8")

    config_path = root / "lightrag/api/config.py"
    config = config_path.read_text(encoding="utf-8")
    config = _replace_exact(config, 'KV_STORAGE = "JsonKVStorage"', 'KV_STORAGE = "PGKVStorage"')
    config = _replace_exact(
        config,
        'VECTOR_STORAGE = "NanoVectorDBStorage"',
        'VECTOR_STORAGE = "QdrantVectorDBStorage"',
    )
    config = _replace_exact(
        config, 'GRAPH_STORAGE = "NetworkXStorage"', 'GRAPH_STORAGE = "Neo4JStorage"'
    )
    config = _replace_exact(
        config,
        'DOC_STATUS_STORAGE = "JsonDocStatusStorage"',
        'DOC_STATUS_STORAGE = "PGDocStatusStorage"',
    )
    config_path.write_text(config, encoding="utf-8")

    core_path = root / "lightrag/lightrag.py"
    core = core_path.read_text(encoding="utf-8")
    core = _replace_exact(
        core, 'kv_storage: str = field(default="JsonKVStorage")',
        'kv_storage: str = field(default="PGKVStorage")'
    )
    core = _replace_exact(
        core, 'vector_storage: str = field(default="NanoVectorDBStorage")',
        'vector_storage: str = field(default="QdrantVectorDBStorage")'
    )
    core = _replace_exact(
        core, 'graph_storage: str = field(default="NetworkXStorage")',
        'graph_storage: str = field(default="Neo4JStorage")'
    )
    core = _replace_exact(
        core, 'doc_status_storage: str = field(default="JsonDocStatusStorage")',
        'doc_status_storage: str = field(default="PGDocStatusStorage")'
    )
    core_path.write_text(core, encoding="utf-8")

    pyproject_path = root / "pyproject.toml"
    pyproject = pyproject_path.read_text(encoding="utf-8")
    pyproject = _replace_exact(pyproject, '    "faiss-cpu>=1.7.0,<2.0.0",\n', "")
    pyproject = _replace_exact(pyproject, '    "networkx",\n', "", count=2)
    pyproject = _replace_exact(pyproject, '    "nano-vectordb",\n', "", count=2)
    pyproject_path.write_text(pyproject, encoding="utf-8")

    for relative in (*_REMOVED_BACKENDS, *_REMOVED_TOOLS):
        path = root / relative
        if not path.is_file():
            raise RuntimeError(f"Expected optional runtime file is missing before prune: {path}")
        path.unlink()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    args = parser.parse_args()
    prepare(args.source.resolve())


if __name__ == "__main__":
    main()
