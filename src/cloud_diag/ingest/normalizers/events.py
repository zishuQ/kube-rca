from __future__ import annotations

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
        except yaml.YAMLError as exc:
            raise ValueError("Events input is not valid YAML") from exc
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
