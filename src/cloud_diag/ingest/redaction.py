from __future__ import annotations

import json
import re
from typing import Any

import yaml

REDACTION_POLICY_VERSION = "redaction-policy-v3"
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
    r"client-key-data|client-certificate-data|authorization|credential)",
    re.I,
)
_ENV_NAME = re.compile(
    r"(PASSWORD|PASSWD|TOKEN|SECRET|API[_-]?KEY|PRIVATE[_-]?KEY|CREDENTIAL)", re.I
)
_JSON_OBJECT = re.compile(r"\{[^{}]*(?:\{[^{}]*\}[^{}]*)*\}")


def redact_secrets(value: str) -> str:
    """Redact secrets from mixed text, JSON, or YAML while keeping diagnostic fields."""

    return _redact_mixed(value)


def redact_question(value: str) -> str:
    return _redact_mixed(value)


def _redact_mixed(value: str) -> str:
    documents, kind = _try_parse_documents(value)
    if documents is not None:
        redacted = [_redact_data(item, secret_path=False) for item in documents]
        if kind == "json":
            if len(redacted) == 1:
                return json.dumps(redacted[0], ensure_ascii=False)
            return json.dumps(redacted, ensure_ascii=False)
        dumped = "\n---\n".join(
            yaml.safe_dump(item, sort_keys=False, allow_unicode=True).rstrip()
            for item in redacted
        )
        if value.lstrip().startswith("---"):
            dumped = "---\n" + dumped
        return dumped + ("\n" if value.endswith("\n") else "")
    replaced = value
    for match in list(_JSON_OBJECT.finditer(value)):
        snippet = match.group(0)
        try:
            parsed = json.loads(snippet)
        except json.JSONDecodeError:
            continue
        redacted_snippet = json.dumps(_redact_data(parsed), ensure_ascii=False)
        replaced = replaced.replace(snippet, redacted_snippet, 1)
    return _redact_unstructured(replaced)


def _try_parse_documents(value: str) -> tuple[list[Any] | None, str | None]:
    stripped = value.lstrip()
    if stripped.startswith("{") or stripped.startswith("["):
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError:
            parsed = None
        if isinstance(parsed, dict):
            return [parsed], "json"
        if isinstance(parsed, list):
            return parsed, "json"
    try:
        loaded = list(yaml.safe_load_all(value))
    except yaml.YAMLError:
        return None, None
    documents = [item for item in loaded if item is not None]
    if documents and all(isinstance(item, dict | list) for item in documents):
        return documents, "yaml"
    return None, None


def _redact_data(value: Any, *, secret_path: bool = False) -> Any:
    if isinstance(value, dict):
        result: dict[str, Any] = {}
        secret_map = _is_secret_map(value)
        kube_user = _is_kube_user(value)
        for key, item in value.items():
            key_text = str(key)
            child_secret = secret_path or secret_map and key_text in {"data", "stringData"}
            if child_secret and isinstance(item, dict):
                result[key_text] = {
                    str(name): _redact_secret_value(raw) for name, raw in item.items()
                }
                continue
            if kube_user and _SENSITIVE_KEY.search(key_text):
                result[key_text] = _redact_secret_value(item)
                continue
            if key_text == "env" and isinstance(item, list):
                result[key_text] = [_redact_env_entry(entry) for entry in item]
                continue
            if _SENSITIVE_KEY.search(key_text):
                result[key_text] = _redact_secret_value(item)
                continue
            result[key_text] = _redact_data(item, secret_path=child_secret)
        return result
    if isinstance(value, list):
        return [_redact_data(item, secret_path=secret_path) for item in value]
    if secret_path:
        return _redact_secret_value(value)
    if isinstance(value, str):
        return _redact_unstructured(value)
    return value


def _redact_secret_value(value: Any) -> Any:
    if isinstance(value, dict | list):
        return _redact_data(value, secret_path=True)
    if isinstance(value, str) and value:
        return REDACTED
    if isinstance(value, int | float) and not isinstance(value, bool):
        return REDACTED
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
            redacted["valueFrom"] = _redact_data(redacted["valueFrom"], secret_path=True)
    else:
        for key, item in list(redacted.items()):
            redacted[key] = _redact_data(item)
    return redacted


def _is_secret_map(value: dict[str, Any]) -> bool:
    return str(value.get("kind") or "") == "Secret"


def _is_kube_user(value: dict[str, Any]) -> bool:
    return any(key in value for key in ("client-key-data", "client-certificate-data", "token"))


def _redact_unstructured(value: str) -> str:
    redacted = value
    for pattern in _UNSTRUCTURED_PATTERNS:
        if pattern.groups:
            redacted = pattern.sub(rf"\1{REDACTED}", redacted)
        else:
            redacted = pattern.sub(REDACTED_KEY, redacted)
    return redacted
