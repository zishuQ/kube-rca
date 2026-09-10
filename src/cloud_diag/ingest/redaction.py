from __future__ import annotations

import json
import re
from typing import Any

import yaml

REDACTION_POLICY_VERSION = "redaction-policy-v5"
REDACTED = "[REDACTED]"
REDACTED_KEY = "[REDACTED_PRIVATE_KEY]"

_UNSTRUCTURED_PATTERNS = [
    re.compile(r"(?i)(authorization:\s*bearer\s+)[A-Za-z0-9._~+/=-]+"),
    re.compile(
        r"""(?i)((?:["']?)(?:password|passwd|token|secret|credential|api[_-]?key)"""
        r"""["']?\s*[:=]\s*)(?:"(?:\\.|[^"\\])*"|'[^']*'|[^\s,;]+)"""
    ),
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
_FENCE_OPEN = re.compile(r"^[ \t]{0,3}(`{3,}|~{3,})[^\n]*$")
_MAX_DEPTH = 32
_MAX_PARSE_CHARS = 2_000_000


def redact_secrets(value: str) -> str:
    """Redact secrets from mixed text, JSON, or YAML while keeping diagnostic fields."""

    return _redact_mixed(value)


def redact_question(value: str) -> str:
    return _redact_mixed(value)


def _redact_mixed(value: str, *, depth: int = 0) -> str:
    if depth >= _MAX_DEPTH or len(value) > _MAX_PARSE_CHARS:
        return REDACTED
    value = value.replace("\r\n", "\n").replace("\r", "\n")
    # Markdown permits longer closing fences and unclosed fences through EOF.
    # Scan once instead of relying on an exact-indent/exact-length backreference.
    lines = value.splitlines(keepends=True)
    index = 0
    parts: list[str] = []
    while index < len(lines):
        opening = _FENCE_OPEN.fullmatch(lines[index].rstrip("\n"))
        if opening is None:
            parts.append(lines[index])
            index += 1
            continue
        fence = opening.group(1)
        closing = re.compile(
            r"[ \t]{0,3}" + re.escape(fence[0]) + "{" + str(len(fence)) + r",}[ \t]*"
        )
        end = index + 1
        while end < len(lines) and not closing.fullmatch(lines[end].rstrip("\n")):
            end += 1
        body = "".join(lines[index + 1 : end])
        parts.extend((lines[index], _redact_mixed(body, depth=depth + 1)))
        if end < len(lines):
            if body.endswith("\n") and not parts[-1].endswith("\n"):
                parts.append("\n")
            parts.append(lines[end])
        index = end + 1
    value = "".join(parts)
    documents, kind = _try_parse_documents(value)
    if documents is not None:
        redacted = [_redact_data(item, depth=depth + 1) for item in documents]
        if kind == "json":
            if len(redacted) == 1:
                return json.dumps(redacted[0], ensure_ascii=False)
            return json.dumps(redacted, ensure_ascii=False)
        dumped = "\n---\n".join(
            yaml.safe_dump(item, sort_keys=False, allow_unicode=True).rstrip() for item in redacted
        )
        if value.lstrip().startswith("---"):
            dumped = "---\n" + dumped
        return dumped + ("\n" if value.endswith("\n") else "")
    decoder = json.JSONDecoder()
    parts = []
    start = 0
    index = 0
    attempts = 0
    while index < len(value):
        if value[index] not in "{[":
            index += 1
            continue
        attempts += 1
        if attempts > 4096:
            parts.extend((value[start:index], REDACTED))
            return _redact_unstructured("".join(parts))
        try:
            parsed, end = decoder.raw_decode(value, index)
        except (ValueError, RecursionError):
            index += 1
            continue
        if isinstance(parsed, dict | list):
            parts.extend(
                (
                    value[start:index],
                    json.dumps(_redact_data(parsed, depth=depth + 1), ensure_ascii=False),
                )
            )
            start = end
        index = end
    parts.append(value[start:])
    return _redact_unstructured("".join(parts))


def _try_parse_documents(value: str) -> tuple[list[Any] | None, str | None]:
    stripped = value.lstrip()
    if stripped.startswith("{") or stripped.startswith("["):
        try:
            parsed = json.loads(value)
        except (ValueError, RecursionError):
            parsed = None
        if isinstance(parsed, dict):
            return [parsed], "json"
        if isinstance(parsed, list):
            return [parsed], "json"
    try:
        loaded = list(yaml.safe_load_all(value))
    except (yaml.YAMLError, RecursionError, ValueError):
        return None, None
    documents = [item for item in loaded if item is not None]
    if documents and all(isinstance(item, dict | list) for item in documents):
        return documents, "yaml"
    return None, None


def _redact_data(
    value: Any,
    *,
    secret_path: bool = False,
    depth: int = 0,
    ancestors: frozenset[int] = frozenset(),
    remaining: list[int] | None = None,
) -> Any:
    remaining = remaining if remaining is not None else [10_000]
    if depth >= _MAX_DEPTH or remaining[0] <= 0:
        return REDACTED
    remaining[0] -= 1
    if isinstance(value, dict | list):
        if id(value) in ancestors:
            return REDACTED
        ancestors = ancestors | {id(value)}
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
                result[key_text] = [
                    _redact_env_entry(
                        entry, depth=depth + 1, ancestors=ancestors, remaining=remaining
                    )
                    for entry in item
                ]
                continue
            if _SENSITIVE_KEY.search(key_text):
                result[key_text] = _redact_secret_value(item)
                continue
            result[key_text] = _redact_data(
                item,
                secret_path=child_secret,
                depth=depth + 1,
                ancestors=ancestors,
                remaining=remaining,
            )
        return result
    if isinstance(value, list):
        return [
            _redact_data(
                item,
                secret_path=secret_path,
                depth=depth + 1,
                ancestors=ancestors,
                remaining=remaining,
            )
            for item in value
        ]
    if secret_path:
        return _redact_secret_value(value)
    if isinstance(value, str):
        return _redact_mixed(value, depth=depth + 1)
    return value


def _redact_secret_value(value: Any) -> Any:
    if isinstance(value, dict | list):
        # Once a field is known to be sensitive, its internal shape is irrelevant.
        return REDACTED
    if isinstance(value, str) and value:
        return REDACTED
    if isinstance(value, int | float) and not isinstance(value, bool):
        return REDACTED
    return value


def _redact_env_entry(
    entry: Any,
    *,
    depth: int = 0,
    ancestors: frozenset[int] = frozenset(),
    remaining: list[int] | None = None,
) -> Any:
    if not isinstance(entry, dict):
        return _redact_data(entry, depth=depth, ancestors=ancestors, remaining=remaining)
    if depth >= _MAX_DEPTH or id(entry) in ancestors:
        return REDACTED
    name = str(entry.get("name") or "")
    redacted = dict(entry)
    if _ENV_NAME.search(name) or _SENSITIVE_KEY.search(name):
        if "value" in redacted:
            redacted["value"] = REDACTED
        if "valueFrom" in redacted:
            redacted["valueFrom"] = _redact_secret_value(redacted["valueFrom"])
    else:
        for key, item in list(redacted.items()):
            redacted[key] = _redact_data(
                item, depth=depth + 1, ancestors=ancestors | {id(entry)}, remaining=remaining
            )
    return redacted


def _is_secret_map(value: dict[str, Any]) -> bool:
    return str(value.get("kind") or "") == "Secret"


def _is_kube_user(value: dict[str, Any]) -> bool:
    return any(key in value for key in ("client-key-data", "client-certificate-data", "token"))


def _redact_unstructured(value: str) -> str:
    redacted = value
    for pattern in _UNSTRUCTURED_PATTERNS:
        if pattern.groups:

            def replace(match: re.Match[str]) -> str:
                original = match.group(0)[len(match.group(1)) :]
                quote = original[:1] if original[:1] in {"'", '"'} else ""
                return match.group(1) + quote + REDACTED + quote

            redacted = pattern.sub(replace, redacted)
        else:
            redacted = pattern.sub(REDACTED_KEY, redacted)
    return redacted
