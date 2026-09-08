from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path


def test_vendored_source_and_full_patch_series_are_reproducible(tmp_path: Path) -> None:
    root = Path(__file__).resolve().parents[2]
    lock = json.loads((root / "versions.lock.json").read_text(encoding="utf-8"))["lightrag"]
    source = root / lock["source_path"]
    verifier = root / "scripts" / "verify_lightrag_vendor.py"
    verified = subprocess.run(
        [sys.executable, str(verifier), str(source), "--expected", lock["vendor_sha256"]],
        check=True,
        capture_output=True,
        text=True,
    )
    assert verified.stdout.strip() == lock["vendor_sha256"]

    patched_source = tmp_path / "lightrag"
    shutil.copytree(source, patched_source)
    for patch in lock["patches"]:
        patch_path = root / patch["path"]
        assert patch_path.is_file()
        subprocess.run(
            [
                "patch",
                "--dry-run",
                "--batch",
                "--fuzz=0",
                "-d",
                str(patched_source),
                "-p1",
                "-i",
                str(patch_path),
            ],
            check=True,
            capture_output=True,
            text=True,
        )
        subprocess.run(
            [
                "patch",
                "--batch",
                "--fuzz=0",
                "-d",
                str(patched_source),
                "-p1",
                "-i",
                str(patch_path),
            ],
            check=True,
            capture_output=True,
            text=True,
        )

    subprocess.run(
        [
            sys.executable,
            str(root / "scripts/prepare_lightrag_runtime.py"),
            str(patched_source),
        ],
        check=True,
        capture_output=True,
        text=True,
    )

    for path in (
        patched_source / "lightrag/api/extensions.py",
        patched_source / "lightrag/api/lightrag_server.py",
        patched_source / "lightrag/strategies.py",
    ):
        subprocess.run([sys.executable, "-m", "py_compile", str(path)], check=True)

    neo4j_source = (patched_source / "lightrag/kg/neo4j_impl.py").read_text(
        encoding="utf-8"
    )
    assert "MATCH (a:`{workspace_label}`)-[r]->(b:`{workspace_label}`)" in neo4j_source

    assert not any(
        (patched_source / path).exists()
        for path in (
            "lightrag/kg/faiss_impl.py",
            "lightrag/kg/json_doc_status_impl.py",
            "lightrag/kg/json_kv_impl.py",
            "lightrag/kg/nano_vector_db_impl.py",
            "lightrag/kg/networkx_impl.py",
            "lightrag/tools/migrate_llm_cache.py",
            "lightrag/tools/prepare_qdrant_legacy_data.py",
            "lightrag/tools/rebuild_vdb.py",
        )
    )
    assert (patched_source / "lightrag/tools/__init__.py").is_file()
    source_conflict_repair = patched_source / "lightrag/tools/source_conflict_repair.py"
    assert source_conflict_repair.is_file()
    subprocess.run([sys.executable, "-m", "py_compile", str(source_conflict_repair)], check=True)
    routes = (patched_source / "lightrag/api/routers/document_routes.py").read_text(
        encoding="utf-8"
    )
    assert "import sqlite3" not in routes
    assert '"/scan"' not in routes
    storage_registry = (patched_source / "lightrag/kg/__init__.py").read_text(
        encoding="utf-8"
    )
    assert "JsonKVStorage" not in storage_registry
    assert "NetworkXStorage" not in storage_registry
    assert "FaissVectorDBStorage" not in storage_registry
    pyproject = (patched_source / "pyproject.toml").read_text(encoding="utf-8")
    assert "faiss-cpu" not in pyproject
    assert all(
        storage in storage_registry
        for storage in (
            "PGKVStorage",
            "PGDocStatusStorage",
            "QdrantVectorDBStorage",
            "Neo4JStorage",
        )
    )
