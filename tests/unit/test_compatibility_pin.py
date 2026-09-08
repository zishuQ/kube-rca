from __future__ import annotations

import json
from pathlib import Path

from cloud_diag.compat import (
    LIGHTRAG_COMMIT,
    LIGHTRAG_EXTENSION_VERSION,
    LIGHTRAG_KG_PATCH_SHA256,
    LIGHTRAG_PATCH_SHA256,
    LIGHTRAG_RUNTIME_PRUNER_SHA256,
    LIGHTRAG_UPSTREAM_TREE,
    LIGHTRAG_VENDOR_SHA256,
    LIGHTRAG_VERSION,
)


def test_runtime_pin_matches_lock_manifest() -> None:
    root = Path(__file__).resolve().parents[2]
    manifest = json.loads((root / "versions.lock.json").read_text(encoding="utf-8"))
    assert manifest["lightrag"]["version"] == LIGHTRAG_VERSION
    assert manifest["lightrag"]["git_commit"] == LIGHTRAG_COMMIT
    assert manifest["lightrag"]["git_tree"] == LIGHTRAG_UPSTREAM_TREE
    assert manifest["lightrag"]["vendor_sha256"] == LIGHTRAG_VENDOR_SHA256
    assert manifest["lightrag"]["patches"][0]["sha256"] == LIGHTRAG_PATCH_SHA256
    assert manifest["lightrag"]["patches"][1]["sha256"] == LIGHTRAG_KG_PATCH_SHA256
    assert manifest["lightrag"]["runtime_pruner"]["sha256"] == LIGHTRAG_RUNTIME_PRUNER_SHA256
    assert manifest["lightrag"]["extension"]["version"] == LIGHTRAG_EXTENSION_VERSION
