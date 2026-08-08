from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv as _load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def load_env(path: Path | None = None) -> Path | None:
    """Load the local dotenv file without overriding real environment values.

    Compose injects environment variables itself, so a missing ``.env`` is
    intentionally harmless inside containers and production deployments.
    ``CLOUD_DIAG_ENV_FILE`` is provided for local scripts that use a different
    configuration file.
    """

    configured_path = os.environ.get("CLOUD_DIAG_ENV_FILE")
    env_path = (
        path if path is not None else Path(configured_path) if configured_path else None
    )
    resolved = env_path or (PROJECT_ROOT / ".env")
    if not resolved.is_file():
        return None
    _load_dotenv(resolved, override=False)
    return resolved
