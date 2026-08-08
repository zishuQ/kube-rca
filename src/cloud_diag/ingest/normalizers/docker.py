from __future__ import annotations

import re
from typing import Any

import yaml

from cloud_diag.ingest.normalizers.base import BaseNormalizer, DocumentInput, NormalizationContext
from cloud_diag.provenance.models import NormalizedSection

_FROM = re.compile(r"^\s*FROM\s+([^\s]+)(?:\s+AS\s+([^\s]+))?", re.IGNORECASE)


class DockerNormalizer(BaseNormalizer):
    kinds = frozenset({"dockerfile", "docker_compose"})

    def normalize(
        self, document: DocumentInput, context: NormalizationContext
    ) -> list[NormalizedSection]:
        if document.kind == "docker_compose":
            return self._compose(document)
        return self._dockerfile(document)

    def _dockerfile(self, document: DocumentInput) -> list[NormalizedSection]:
        stages: list[tuple[str, list[str], str]] = []
        current_name = "preamble"
        current_image = ""
        current_lines: list[str] = []
        for line in document.content.replace("\r\n", "\n").splitlines():
            match = _FROM.match(line)
            if match and current_lines:
                stages.append((current_name, current_lines, current_image))
                current_lines = []
            if match:
                current_image = match.group(1)
                current_name = match.group(2) or f"stage-{len(stages) + 1}"
            current_lines.append(line)
        if current_lines:
            stages.append((current_name, current_lines, current_image))
        return [
            NormalizedSection(
                anchor=f"stage-{index + 1}-{name.lower()}",
                title=f"Dockerfile stage {name}",
                content="\n".join(lines).strip(),
                metadata={
                    "kind": "dockerfile",
                    "path": document.path,
                    "normalization_version": "v1",
                    "stage": name,
                    "base_image": image,
                },
            )
            for index, (name, lines, image) in enumerate(stages)
            if "\n".join(lines).strip()
        ]

    def _compose(self, document: DocumentInput) -> list[NormalizedSection]:
        parsed = yaml.safe_load(document.content)
        if not isinstance(parsed, dict):
            raise ValueError("Docker Compose must contain a mapping")
        services = parsed.get("services", {})
        if not isinstance(services, dict):
            raise ValueError("Docker Compose services must be a mapping")
        sections: list[NormalizedSection] = []
        for name, definition in services.items():
            typed_definition: Any = definition
            sections.append(
                NormalizedSection(
                    anchor=f"service-{name}",
                    title=f"Docker Compose service {name}",
                    content=yaml.safe_dump(
                        {"services": {name: typed_definition}}, allow_unicode=True, sort_keys=False
                    ),
                    metadata={
                        "kind": "docker_compose",
                        "path": document.path,
                        "normalization_version": "v1",
                        "service": str(name),
                    },
                )
            )
        for key in ("networks", "volumes", "configs", "secrets"):
            if key in parsed:
                sections.append(
                    NormalizedSection(
                        anchor=key,
                        title=f"Docker Compose {key}",
                        content=yaml.safe_dump(
                            {key: parsed[key]}, allow_unicode=True, sort_keys=False
                        ),
                        metadata={
                            "kind": "docker_compose",
                            "path": document.path,
                            "normalization_version": "v1",
                        },
                    )
                )
        return sections
