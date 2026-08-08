#!/usr/bin/env python3
"""Rebuild corpus metadata and normalized files from existing raw checkouts.

The download script is the normal entry point. This small wrapper is useful
when raw files were copied separately or normalization rules were updated.
"""

from __future__ import annotations

import argparse

import download_and_prepare as pipeline


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--product", choices=sorted(pipeline.SOURCES), action="append")
    args = parser.parse_args()
    products = args.product or list(pipeline.SOURCES)
    records = []
    for product in products:
        repo = pipeline.REPOS_DIR / product
        if not pipeline.is_valid_checkout(repo):
            raise SystemExit(
                f"Missing valid checkout for {product}: run python download_and_prepare.py first"
            )
        pipeline.copy_license(product, repo)
        records.extend(pipeline.prepare_product(product, repo, pipeline.commit_sha(repo)))
    existing = []
    manifest = pipeline.CORPUS_DIR / "manifest.jsonl"
    if manifest.exists() and args.product:
        selected = set(products)
        for line in manifest.read_text(encoding="utf-8").splitlines():
            if line.strip():
                item = pipeline.json.loads(line)
                if item.get("product") not in selected:
                    existing.append(item)
    pipeline.write_outputs(existing + records)
    print(f"Normalized {len(records)} documents")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
