from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import yaml

_ASCII_TOKEN = re.compile(r"[A-Za-z][A-Za-z0-9_.:/@+-]*|\d+(?:\.\d+)*")
_CJK_RUN = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]+")


class MixedTokenizer:
    """PostgreSQL BM25 input: code-aware ASCII terms and deterministic CJK bigrams."""

    def tokens(self, text: str) -> list[str]:
        result = [match.group(0).lower() for match in _ASCII_TOKEN.finditer(text)]
        for match in _CJK_RUN.finditer(text):
            value = match.group(0)
            if len(value) == 1:
                result.append(value)
            else:
                result.extend(value[index : index + 2] for index in range(len(value) - 1))
        return _stable_unique(result)

    def normalize_for_search(self, text: str) -> str:
        return " ".join(self.tokens(text))


class TerminologyGuard:
    def __init__(self, protected_terms: list[str], aliases: dict[str, list[str]]) -> None:
        self.protected_terms = sorted(set(protected_terms), key=len, reverse=True)
        self.aliases = aliases
        escaped = [re.escape(term) for term in self.protected_terms]
        self._pattern = re.compile("|".join(escaped), re.IGNORECASE) if escaped else None

    @classmethod
    def load(cls, path: Path) -> TerminologyGuard:
        with path.open("r", encoding="utf-8") as stream:
            payload: Any = yaml.safe_load(stream) or {}
        if not isinstance(payload, dict):
            raise ValueError("Terminology configuration must be an object")
        raw_terms = payload.get("protected_terms", [])
        raw_aliases = payload.get("aliases", {})
        if not isinstance(raw_terms, list) or not isinstance(raw_aliases, dict):
            raise ValueError("Invalid terminology configuration")
        aliases = {
            str(key): [str(item) for item in value]
            for key, value in raw_aliases.items()
            if isinstance(value, list)
        }
        return cls([str(term) for term in raw_terms], aliases)

    def extract(self, text: str) -> list[str]:
        if not self._pattern:
            return []
        canonical = {term.lower(): term for term in self.protected_terms}
        found = [canonical[match.group(0).lower()] for match in self._pattern.finditer(text)]
        return _stable_unique(found)

    def alias_terms(self, text: str) -> list[str]:
        result: list[str] = []
        for phrase, aliases in self.aliases.items():
            if phrase in text:
                result.extend(aliases)
        return _stable_unique(result)

    def assert_preserved(self, source: str, rewritten: str) -> bool:
        rewritten_lower = rewritten.lower()
        return all(term.lower() in rewritten_lower for term in self.extract(source))


def contains_cjk(text: str) -> bool:
    return _CJK_RUN.search(text) is not None


def _stable_unique(values: list[str]) -> list[str]:
    return list(dict.fromkeys(value for value in values if value))
