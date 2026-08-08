#!/usr/bin/env python3
"""Verify corpus provenance, paths, hashes, and required source coverage."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent
CORPUS_DIR = ROOT / "corpus"
# The published corpus is intentionally scoped to Kubernetes bilingual docs.
# Archived raw/normalized trees may still exist locally for reproducibility,
# but they are not part of the active manifest or index.
REQUIRED_PRODUCTS = {"kubernetes"}
REQUIRED_FIELDS = {
    "document_id", "product", "source_repository", "source_path", "source_url",
    "canonical_url", "commit_sha", "language", "version", "title", "translation_status",
    "paired_document_id", "license", "original_path", "normalized_path",
    "sha256_original", "sha256_normalized", "tags", "is_troubleshooting",
}


def digest(path: Path) -> str:
    hasher = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            hasher.update(block)
    return hasher.hexdigest()


def load_manifest(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        raise ValueError(f"missing manifest: {path}")
    records = []
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            value = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(f"invalid JSON at manifest line {line_number}: {exc}") from exc
        if not isinstance(value, dict):
            raise ValueError(f"manifest line {line_number} is not an object")
        records.append(value)
    return records


def verify(corpus_dir: Path = CORPUS_DIR) -> dict[str, Any]:
    records = load_manifest(corpus_dir / "manifest.jsonl")
    errors: list[str] = []
    ids = [str(record.get("document_id", "")) for record in records]
    duplicates = [item for item, count in Counter(ids).items() if count > 1]
    if duplicates:
        errors.append(f"duplicate document_id: {', '.join(duplicates[:5])}")
    products = {record.get("product") for record in records}
    missing_products = REQUIRED_PRODUCTS - products
    if missing_products:
        errors.append(f"missing products: {', '.join(sorted(missing_products))}")
    unexpected_products = products - REQUIRED_PRODUCTS
    if unexpected_products:
        errors.append(f"unexpected products: {', '.join(sorted(unexpected_products))}")
    for product in sorted(REQUIRED_PRODUCTS):
        for tree in ("raw", "normalized"):
            if not (corpus_dir / tree / product).is_dir():
                errors.append(f"missing {tree} source directory: {product}")
        if not any(
            path.is_file() and path.name.lower().startswith("license")
            for path in (corpus_dir / "raw" / product).glob("LICENSE*")
        ):
            errors.append(f"missing license file: {product}")
        central_license = corpus_dir / "licenses" / f"{product}-LICENSE"
        if not central_license.is_file() or central_license.stat().st_size == 0:
            errors.append(f"missing central license file: {central_license}")
    counts: Counter[tuple[str, str, str]] = Counter()
    bytes_original = 0
    bytes_normalized = 0
    for index, record in enumerate(records, start=1):
        missing = REQUIRED_FIELDS - record.keys()
        if missing:
            errors.append(f"record {index} missing fields: {', '.join(sorted(missing))}")
            continue
        original = corpus_dir / str(record["original_path"]).removeprefix("corpus/")
        normalized = corpus_dir / str(record["normalized_path"]).removeprefix("corpus/")
        if not original.is_file():
            errors.append(f"missing original file: {record['original_path']}")
            continue
        if not normalized.is_file() or normalized.stat().st_size == 0:
            errors.append(f"missing or empty normalized file: {record['normalized_path']}")
            continue
        if digest(original) != record["sha256_original"]:
            errors.append(f"original hash mismatch: {record['document_id']}")
        if digest(normalized) != record["sha256_normalized"]:
            errors.append(f"normalized hash mismatch: {record['document_id']}")
        if not record["source_repository"] or not record["commit_sha"] or not record["license"] or not record["language"]:
            errors.append(f"missing provenance fields: {record['document_id']}")
        counts[(str(record["product"]), str(record["language"]), str(record["version"]))] += 1
        bytes_original += original.stat().st_size
        bytes_normalized += normalized.stat().st_size
    kubernetes_en = sum(value for (product, language, _), value in counts.items() if product == "kubernetes" and language == "en")
    kubernetes_zh = sum(value for (product, language, _), value in counts.items() if product == "kubernetes" and language == "zh-cn")
    if not kubernetes_en:
        errors.append("Kubernetes English documents are empty")
    if not kubernetes_zh:
        errors.append("Kubernetes Chinese documents are empty")
    result = {
        "documents": len(records),
        "products": sorted(products),
        "counts": {"|".join(key): value for key, value in sorted(counts.items())},
        "bytes_original": bytes_original,
        "bytes_normalized": bytes_normalized,
        "errors": errors,
    }
    if errors:
        raise ValueError(json.dumps(result, ensure_ascii=False, indent=2))
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus-dir", default=str(CORPUS_DIR))
    args = parser.parse_args()
    try:
        result = verify(Path(args.corpus_dir).resolve())
    except (OSError, ValueError) as exc:
        print(f"CORPUS VERIFICATION FAILED\n{exc}", file=sys.stderr)
        return 1
    print("CORPUS VERIFICATION PASSED")
    print(f"Documents: {result['documents']}")
    print(f"Original bytes: {result['bytes_original']:,}")
    print(f"Normalized bytes: {result['bytes_normalized']:,}")
    for key, count in result["counts"].items():
        print(f"{key}: {count}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
