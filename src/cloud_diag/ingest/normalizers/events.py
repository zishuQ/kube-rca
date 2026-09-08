from __future__ import annotations

import re
from typing import Any

import yaml

from cloud_diag.ingest.normalizers.base import BaseNormalizer, DocumentInput, NormalizationContext
from cloud_diag.provenance.models import NormalizedSection


class EventsNormalizer(BaseNormalizer):
    kinds = frozenset({"events"})

    def normalize(
        self, document: DocumentInput, context: NormalizationContext
    ) -> list[NormalizedSection]:
        try:
            documents = list(yaml.safe_load_all(document.content))
        except yaml.YAMLError:
            documents = []
        if not _contains_event_object(documents):
            documents = _parse_describe_events(document.content)
        if not documents:
            raise ValueError("Events input is not valid YAML or kubectl describe output")
        items: list[Any] = []
        for parsed in documents:
            if parsed is None:
                continue
            if isinstance(parsed, dict) and isinstance(parsed.get("items"), list):
                items.extend(parsed["items"])
            elif isinstance(parsed, list):
                items.extend(parsed)
            elif isinstance(parsed, dict):
                items.append(parsed)
            else:
                raise ValueError("Events input must be an Event, EventList or array")
        sections: list[NormalizedSection] = []
        for index, item in enumerate(items[:1000]):
            if not isinstance(item, dict):
                continue
            involved = item.get("involvedObject") or item.get("regarding") or {}
            if not isinstance(involved, dict):
                involved = {}
            reason = str(item.get("reason", "Unknown"))
            object_name = str(involved.get("name", "unknown"))
            content = yaml.safe_dump(
                {
                    "involvedObject": involved,
                    "reason": reason,
                    "type": item.get("type"),
                    "message": item.get("message") or item.get("note"),
                    "firstTimestamp": item.get("firstTimestamp") or item.get("eventTime"),
                    "lastTimestamp": item.get("lastTimestamp"),
                    "count": item.get("count") or item.get("deprecatedCount"),
                },
                allow_unicode=True,
                sort_keys=False,
            )
            sections.append(
                NormalizedSection(
                    anchor=f"event-{index + 1}-{reason.lower()}",
                    title=f"Event {reason} on {object_name}",
                    content=content,
                    metadata={
                        "kind": "events",
                        "path": document.path,
                        "normalization_version": "v1",
                        "reason": reason,
                        "object_kind": str(involved.get("kind", "")),
                        "object_name": object_name,
                    },
                )
            )
        if not sections:
            raise ValueError("Events input did not contain a valid event")
        return sections


def _contains_event_object(documents: list[Any]) -> bool:
    for item in documents:
        if isinstance(item, list) and _contains_event_object(item):
            return True
        if isinstance(item, dict) and (
            isinstance(item.get("items"), list)
            or "reason" in item
            or "involvedObject" in item
            or "regarding" in item
        ):
            return True
    return False


def _parse_describe_events(content: str) -> list[dict[str, Any]]:
    """Parse the whitespace table printed by ``kubectl describe``."""
    parsed: list[dict[str, Any]] = []
    for line in content.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("Type ") or set(stripped) <= {"-", " "}:
            continue
        match = re.match(r"^(Normal|Warning)\s+(\S+)\s+(.+)$", stripped)
        if not match:
            continue
        event_type, reason, message = match.groups()
        parsed.append(
            {
                "type": event_type,
                "reason": reason,
                "message": message,
                "involvedObject": {"name": "unknown"},
            }
        )
    return parsed
