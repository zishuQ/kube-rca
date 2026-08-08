from __future__ import annotations

import argparse
import hashlib
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser(description="Calculate the ingestion aggregate SHA-256")
    parser.add_argument("files", nargs="+", type=Path)
    args = parser.parse_args()
    contents = [path.read_text(encoding="utf-8") for path in args.files]
    digest = hashlib.sha256("\x1e".join(contents).encode("utf-8")).hexdigest()
    print(digest)


if __name__ == "__main__":
    main()

