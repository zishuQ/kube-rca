from __future__ import annotations

from typing import Any

import yaml

from cloud_diag.ingest.normalizers.base import BaseNormalizer, DocumentInput, NormalizationContext
from cloud_diag.provenance.models import NormalizedSection


def _resource_name(value: dict[str, Any], index: int) -> str:
    metadata = value.get("metadata")
    if isinstance(metadata, dict) and metadata.get("name"):
        return str(metadata["name"])
    return f"resource-{index + 1}"


class KubernetesYamlNormalizer(BaseNormalizer):
    kinds = frozenset({"kubernetes_yaml"})

    def normalize(
        self, document: DocumentInput, context: NormalizationContext
    ) -> list[NormalizedSection]:
        try:
            loaded = list(yaml.safe_load_all(document.content))
        except yaml.YAMLError as exc:
            # Official examples sometimes embed shell quoting or templating
            # that is intentionally not valid YAML. Preserve the complete
            # source instead of dropping it during corpus ingestion.
            return [
                NormalizedSection(
                    anchor="document",
                    title=document.path.rsplit("/", 1)[-1],
                    content=document.content.strip(),
                    metadata={
                        "kind": "kubernetes_yaml",
                        "path": document.path,
                        "parse_error": type(exc).__name__,
                        "normalization_version": "v1",
                    },
                )
            ]
        if len(loaded) > 200:
            raise ValueError("A YAML input may contain at most 200 documents")
        sections: list[NormalizedSection] = []
        for index, value in enumerate(loaded):
            if value is None:
                continue
            if not isinstance(value, dict):
                rendered = yaml.safe_dump(value, allow_unicode=True, sort_keys=False)
                sections.append(
                    NormalizedSection(
                        anchor=f"document-{index + 1}",
                        title=f"YAML document {index + 1}",
                        content=rendered,
                        metadata={
                            "kind": "kubernetes_yaml",
                            "path": document.path,
                            "normalization_version": "v1",
                        },
                    )
                )
                continue
            kind = str(value.get("kind", "Unknown"))
            name = _resource_name(value, index)
            api_version = str(value.get("apiVersion", ""))
            rendered = yaml.safe_dump(value, allow_unicode=True, sort_keys=False)
            base = f"{kind.lower()}-{name.lower()}".replace("_", "-")
            base_metadata = {
                "kind": "kubernetes_yaml",
                "path": document.path,
                "api_version": api_version,
                "resource_kind": kind,
                "resource_name": name,
                "normalization_version": "v1",
            }
            if len(rendered) <= 8_000:
                sections.append(
                    NormalizedSection(
                        anchor=base,
                        title=f"{kind}/{name}",
                        content=rendered,
                        metadata=base_metadata,
                    )
                )
            else:
                # Keep the resource identity searchable, but do not index the
                # full oversized resource together with every field section.
                resource_metadata = value.get("metadata")
                summary_metadata: dict[str, Any] = {}
                if isinstance(resource_metadata, dict):
                    for key in ("name", "namespace", "uid"):
                        if resource_metadata.get(key) is not None:
                            summary_metadata[key] = resource_metadata[key]
                summary = yaml.safe_dump(
                    {
                        "apiVersion": api_version,
                        "kind": kind,
                        "metadata": summary_metadata,
                    },
                    allow_unicode=True,
                    sort_keys=False,
                )
                sections.append(
                    NormalizedSection(
                        anchor=base,
                        title=f"{kind}/{name}",
                        content=summary,
                        metadata={**base_metadata, "oversized_resource": True},
                    )
                )
                for key, child in value.items():
                    if key in {"apiVersion", "kind"}:
                        continue
                    if child is None:
                        continue
                    sections.append(
                        NormalizedSection(
                            anchor=f"{base}-{key}",
                            title=f"{kind}/{name} .{key}",
                            content=yaml.safe_dump(
                                {key: child}, allow_unicode=True, sort_keys=False
                            ),
                            metadata={**base_metadata, "field_path": f".{key}"},
                        )
                    )
        if not sections:
            raise ValueError("YAML input did not contain any document")
        return sections
