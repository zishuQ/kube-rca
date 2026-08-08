from __future__ import annotations

import argparse
import hashlib
from pathlib import Path

EXCLUDED_PARTS = {".git", "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache"}


def vendor_digest(root: Path) -> str:
    """Hash every distributable upstream file with stable path framing."""

    digest = hashlib.sha256()
    files = sorted(
        path
        for path in root.rglob("*")
        if path.is_file() and not EXCLUDED_PARTS.intersection(path.relative_to(root).parts)
    )
    for path in files:
        relative = path.relative_to(root).as_posix().encode("utf-8")
        content = path.read_bytes()
        digest.update(len(relative).to_bytes(8, "big"))
        digest.update(relative)
        digest.update(len(content).to_bytes(8, "big"))
        digest.update(content)
    return digest.hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser(description="Verify the vendored LightRAG source tree")
    parser.add_argument("root", type=Path)
    parser.add_argument("--expected")
    args = parser.parse_args()
    actual = vendor_digest(args.root)
    if args.expected and actual != args.expected:
        raise SystemExit(f"LightRAG vendor digest mismatch: expected {args.expected}, got {actual}")
    print(actual)


if __name__ == "__main__":
    main()
