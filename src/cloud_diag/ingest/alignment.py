from __future__ import annotations

import re
import unicodedata

from cloud_diag.provenance.hashing import stable_id
from cloud_diag.provenance.models import NormalizedSection, SourceDescriptor


def _canonical_key(value: str) -> str:
    normalized = unicodedata.normalize("NFKC", value).lower().strip()
    return re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "-", normalized).strip("-")


class AlignmentService:
    """Assign deterministic bilingual page/section ids from explicit mappings.

    The importer may provide a section mapping derived from a trusted manifest
    document pair.  Generic API ingestion still falls back to the section
    anchor and therefore never infers a cross-language match from content.
    """

    def decorate(
        self, source: SourceDescriptor, sections: list[NormalizedSection]
    ) -> list[NormalizedSection]:
        page_key = str(source.metadata.get("alignment_key") or source.canonical_url)
        group_id = stable_id("align_page", source.product, source.product_version, page_key)
        section_map = source.metadata.get("section_alignment", {})
        if not isinstance(section_map, dict):
            section_map = {}
        confidence_map = source.metadata.get("section_alignment_confidence", {})
        if not isinstance(confidence_map, dict):
            confidence_map = {}
        decorated: list[NormalizedSection] = []
        for section in sections:
            explicit_key = section_map.get(section.anchor)
            section_key = str(explicit_key or _canonical_key(section.anchor))
            confidence_value = confidence_map.get(section.anchor)
            if explicit_key and confidence_value is not None:
                try:
                    confidence = min(1.0, max(0.0, float(confidence_value)))
                except (TypeError, ValueError):
                    confidence = 1.0
            else:
                confidence = 1.0 if explicit_key else 0.82
            decorated.append(
                section.model_copy(
                    update={
                        "alignment_group_id": group_id,
                        "alignment_section_id": stable_id(
                            "align_sec", group_id, section_key, length=40
                        ),
                        "alignment_confidence": confidence,
                    }
                )
            )
        return decorated
