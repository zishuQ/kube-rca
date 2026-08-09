from __future__ import annotations

from pathlib import Path


def test_lightrag_compose_defaults_are_safe_and_supported() -> None:
    root = Path(__file__).resolve().parents[2]
    compose = (root / "docker-compose.yml").read_text(encoding="utf-8")
    env_example = (root / ".env.example").read_text(encoding="utf-8")

    assert "RERANK_BINDING: ${LIGHTRAG_RERANK_BINDING:-null}" in compose
    assert "WHITELIST_PATHS: ${LIGHTRAG_WHITELIST_PATHS:-/health}" in compose
    assert "LIGHTRAG_RERANK_BINDING=null" in env_example
    assert "LIGHTRAG_WHITELIST_PATHS=/health" in env_example
    assert "network_mode: ${LIGHTRAG_NETWORK_MODE:-cloud-native-lightrag_default}" in compose
    assert "LIGHTRAG_BASE_URL: ${LIGHTRAG_BASE_URL:-http://lightrag:9621}" in compose
    assert "LIGHTRAG_VECTOR_STORAGE: ${LIGHTRAG_VECTOR_STORAGE:-FaissVectorDBStorage}" in compose
    assert "LIGHTRAG_VECTOR_STORAGE=FaissVectorDBStorage" in env_example

    nginx = (root / "web" / "nginx.conf").read_text(encoding="utf-8")
    assert "proxy_buffering off" in nginx
    assert "proxy_read_timeout 1h" in nginx
