from __future__ import annotations

import json
import re
from typing import Any

import yaml

REDACTION_POLICY_VERSION = "redaction-policy-v2"
REDACTED = "[REDACTED]"
REDACTED_KEY = "[REDACTED_PRIVATE_KEY]"

_UNSTRUCTURED_PATTERNS = [
    re.compile(r"(?i)(authorization:\s*bearer\s+)[A-Za-z0-9._~+/=-]+"),
    re.compile(r"(?i)((?:password|passwd|token|secret|api[_-]?key)\s*[:=]\s*)[^\s,;]+"),
    re.compile(
        r"-----BEGIN [A-Z ]+PRIVATE KEY-----.*?-----END [A-Z ]+PRIVATE KEY-----",
        re.S,
    ),
]
_SENSITIVE_KEY = re.compile(
    r"(password|passwd|token|secret|api[_-]?key|private[_-]?key|"
    r"client-key-data|client-certificate-data|authorization)",
    re.I,
)
_ENV_NAME = re.compile(r"(PASSWORD|PASSWD|TOKEN|SECRET|API[_-]?KEY|PRIVATE[_-]?KEY)", re.I)
_KEEP_DIAGNOSTIC = re.compile(
    r"(CrashLoopBackOff|OOMKilled|ReadinessProbe|LivenessProbe|ImagePullBackOff|"
    r"ErrImagePull|FailedScheduling|exitCode|restartCount|MemoryPressure|"
    r"reason:|Last State)",
    re.I,
)


def redact_secrets(value: str) -> str:
    """Redact secrets from text, JSON, or YAML while keeping diagnostic fields."""

    stripped = value.lstrip()
    parsed: Any | None = None
    if stripped.startswith("{") or stripped.startswith("["):
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError:
            parsed = None
    if parsed is None:
        try:
            loaded = yaml.safe_load(value)
        except yaml.YAMLError:
            loaded = None
        if isinstance(loaded, dict | list):
            parsed = loaded
    if parsed is not None:
        redacted = _redact_data(parsed)
        if isinstance(parsed, dict) or (
            isinstance(parsed, list) and value.lstrip().startswith("-")
        ):
            dumped = yaml.safe_dump(redacted, sort_keys=False, allow_unicode=True)
        else:
            dumped = json.dumps(redacted, ensure_ascii=False)
        return dumped
    return _redact_unstructured(value)


def redact_question(value: str) -> str:
    return _redact_unstructured(value)


def _redact_data(value: Any, *, force: bool = False) -> Any:
    if isinstance(value, dict):
        result: dict[str, Any] = {}
        secret_map = _is_secret_map(value)
        kube_user = _is_kube_user(value)
        for key, item in value.items():
            key_text = str(key)
            if secret_map and key_text in {"data", "stringData"} and isinstance(item, dict):
                result[key_text] = {
                    str(name): (
                        REDACTED if _looks_secret_text(raw) else _redact_data(raw, force=True)
                    )
                    for name, raw in item.items()
                }
                continue
            if kube_user and _SENSITIVE_KEY.search(key_text):
                result[key_text] = (
                    REDACTED if isinstance(item, str) else _redact_data(item, force=True)
                )
                continue
            if key_text == "env" and isinstance(item, list):
                result[key_text] = [_redact_env_entry(entry) for entry in item]
                continue
            if _SENSITIVE_KEY.search(key_text):
                result[key_text] = (
                    REDACTED
                    if isinstance(item, str | int | float)
                    else _redact_data(item, force=True)
                )
                continue
            result[key_text] = _redact_data(item, force=force)
        return result
    if isinstance(value, list):
        return [_redact_data(item, force=force) for item in value]
    if force and isinstance(value, str) and value and not _KEEP_DIAGNOSTIC.search(value):
        return REDACTED
    if isinstance(value, str):
        return _redact_unstructured(value)
    return value


def _redact_env_entry(entry: Any) -> Any:
    if not isinstance(entry, dict):
        return _redact_data(entry)
    name = str(entry.get("name") or "")
    redacted = dict(entry)
    if _ENV_NAME.search(name) or _SENSITIVE_KEY.search(name):
        if "value" in redacted:
            redacted["value"] = REDACTED
        if "valueFrom" in redacted:
            redacted["valueFrom"] = _redact_data(redacted["valueFrom"], force=True)
    else:
        for key, item in list(redacted.items()):
            redacted[key] = _redact_data(item)
    return redacted


def _is_secret_map(value: dict[str, Any]) -> bool:
    kind = str(value.get("kind") or "")
    return kind == "Secret" or "data" in value or "stringData" in value


def _is_kube_user(value: dict[str, Any]) -> bool:
    return any(key in value for key in ("client-key-data", "client-certificate-data", "token"))


def _looks_secret_text(value: Any) -> bool:
    return isinstance(value, str) and bool(value) and not _KEEP_DIAGNOSTIC.search(value)


def _redact_unstructured(value: str) -> str:
    redacted = value
    for pattern in _UNSTRUCTURED_PATTERNS:
        if pattern.groups:
            redacted = pattern.sub(rf"\1{REDACTED}", redacted)
        else:
            redacted = pattern.sub(REDACTED_KEY, redacted)
    return redacted
