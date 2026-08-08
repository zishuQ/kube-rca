from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path


def test_vendored_source_and_patch_series_are_reproducible(tmp_path: Path) -> None:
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

    patch_path = root / lock["patches"][0]["path"]
    patch_text = patch_path.read_text(encoding="utf-8")
    assert "lightrag/api/extensions.py" in patch_text
    assert "lightrag/api/lightrag_server.py" in patch_text
    assert "lightrag/operate.py" not in patch_text
    assert "lightrag/lightrag.py" not in patch_text
    subprocess.run(
        [
            "patch",
            "--dry-run",
            "--batch",
            "--fuzz=0",
            "-d",
            str(source),
            "-p1",
            "-i",
            str(patch_path),
        ],
        check=True,
        capture_output=True,
        text=True,
    )

    patched_source = tmp_path / "lightrag"
    shutil.copytree(source, patched_source)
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
            "-m",
            "py_compile",
            str(patched_source / "lightrag/api/extensions.py"),
            str(patched_source / "lightrag/api/lightrag_server.py"),
        ],
        check=True,
        capture_output=True,
        text=True,
    )

    ollama_patch_path = root / lock["patches"][1]["path"]
    ollama_patch_text = ollama_patch_path.read_text(encoding="utf-8")
    assert "lightrag/llm/ollama.py" in ollama_patch_text
    assert "lightrag/llm/binding_options.py" in ollama_patch_text
    subprocess.run(
        [
            "patch",
            "--dry-run",
            "--batch",
            "--fuzz=0",
            "-d",
            str(source),
            "-p1",
            "-i",
            str(ollama_patch_path),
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
            str(ollama_patch_path),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    subprocess.run(
        [
            sys.executable,
            "-m",
            "py_compile",
            str(patched_source / "lightrag/llm/binding_options.py"),
            str(patched_source / "lightrag/llm/ollama.py"),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
