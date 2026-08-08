from __future__ import annotations

import re

import yaml

from cloud_diag.ingest.normalizers.base import BaseNormalizer, DocumentInput, NormalizationContext
from cloud_diag.provenance.models import NormalizedSection

_TEMPLATE_DIRECTIVE = re.compile(r"{{[-]?\s*([^}]+?)\s*[-]?}}")


class HelmNormalizer(BaseNormalizer):
    kinds = frozenset({"helm"})

    def normalize(
        self, document: DocumentInput, context: NormalizationContext
    ) -> list[NormalizedSection]:
        name = document.path.rsplit("/", 1)[-1]
        lower = name.lower()
        metadata: dict[str, object] = {
            "kind": "helm",
            "path": document.path,
            "normalization_version": "v1",
        }
        if lower in {"chart.yaml", "values.yaml", "values.schema.json"}:
            parsed = yaml.safe_load(document.content)
            if not isinstance(parsed, dict):
                raise ValueError(f"{name} must contain a mapping")
            metadata["helm_file_type"] = lower
            if lower == "chart.yaml":
                metadata["chart_name"] = str(parsed.get("name", ""))
                metadata["chart_version"] = str(parsed.get("version", ""))
        elif "/templates/" in document.path.replace("\\", "/"):
            metadata["helm_file_type"] = "template"
            metadata["template_directives"] = [
                match.group(1)[:200] for match in _TEMPLATE_DIRECTIVE.finditer(document.content)
            ][:100]
            metadata["rendered"] = False
        elif lower == "notes.txt":
            metadata["helm_file_type"] = "notes"
        else:
            metadata["helm_file_type"] = "other"
        return [
            NormalizedSection(
                anchor=name.lower().replace(".", "-"),
                title=f"Helm {name}",
                content=document.content.strip(),
                metadata=metadata,
            )
        ]
