from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import yaml
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr

from cloud_diag.api.deps import require_api_key


def test_a28_default_compose_binds_web_to_loopback() -> None:
    root = Path(__file__).resolve().parents[2]
    compose = yaml.safe_load((root / "docker-compose.yml").read_text(encoding="utf-8"))
    web_ports = compose["services"]["web"]["ports"]
    assert web_ports == ["127.0.0.1:9091:8080"]
    for name in ("api", "postgres", "lightrag", "qdrant", "neo4j"):
        assert "ports" not in compose["services"][name]
        assert "expose" in compose["services"][name]
    bind = yaml.safe_load((root / "docker-compose.bind-data.yml").read_text(encoding="utf-8"))
    assert bind["services"]["lightrag"]["ports"] == ["127.0.0.1:9621:9621"]
    nginx = (root / "web/nginx.conf").read_text(encoding="utf-8")
    assert 'proxy_set_header X-API-Key "${CLOUD_DIAG_API_KEY}"' in nginx
    makefile = (root / "Makefile").read_text(encoding="utf-8")
    assert "--host 127.0.0.1" in makefile


def test_a29_shared_mode_is_not_supported() -> None:
    readme = (Path(__file__).resolve().parents[2] / "README.md").read_text(encoding="utf-8")
    assert "Shared multi-user access is not supported" in readme


def test_a28_backend_rejects_missing_and_wrong_api_key() -> None:
    app = FastAPI()
    app.state.container = SimpleNamespace(
        settings=SimpleNamespace(api_key=SecretStr("local-test-key"))
    )

    @app.get("/protected", dependencies=[Depends(require_api_key)])
    def protected() -> dict[str, str]:
        return {"ok": "yes"}

    client = TestClient(app)
    assert client.get("/protected").status_code == 401
    assert client.get("/protected", headers={"X-API-Key": "wrong"}).status_code == 401
    assert client.get("/protected", headers={"X-API-Key": "local-test-key"}).status_code == 200
