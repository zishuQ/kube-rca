from __future__ import annotations

import os
from pathlib import Path

from cloud_diag.bootstrap import load_env


def test_load_env_does_not_override_environment(tmp_path: Path, monkeypatch) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("CLOUD_DIAG_API_KEY=from-file\nNEW_SETTING=loaded\n", encoding="utf-8")
    monkeypatch.setenv("CLOUD_DIAG_API_KEY", "from-process")
    monkeypatch.delenv("NEW_SETTING", raising=False)

    assert load_env(env_file) == env_file
    assert os.getenv("CLOUD_DIAG_API_KEY") == "from-process"
    assert os.getenv("NEW_SETTING") == "loaded"
