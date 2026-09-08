from __future__ import annotations

import os
from pathlib import Path

import pytest
from pydantic import ValidationError

from cloud_diag.bootstrap import load_env
from cloud_diag.config import AppSettings


def test_load_env_does_not_override_environment(tmp_path: Path, monkeypatch) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("CLOUD_DIAG_API_KEY=from-file\nNEW_SETTING=loaded\n", encoding="utf-8")
    monkeypatch.setenv("CLOUD_DIAG_API_KEY", "from-process")
    monkeypatch.delenv("NEW_SETTING", raising=False)

    assert load_env(env_file) == env_file
    assert os.getenv("CLOUD_DIAG_API_KEY") == "from-process"
    assert os.getenv("NEW_SETTING") == "loaded"


def test_legacy_llm_configuration_is_rejected() -> None:
    with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
        AppSettings.model_validate(
            {
                "llm": {
                    "base_url": "https://legacy.example/v1",
                    "model": "legacy-model",
                }
            }
        )
