from __future__ import annotations

import re
import unicodedata
from hashlib import sha256

from cloud_diag.ingest.normalizers.base import BaseNormalizer, DocumentInput, NormalizationContext
from cloud_diag.provenance.models import NormalizedSection

_HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$", re.MULTILINE)
_MAX_ANCHOR_LENGTH = 400
_MAX_TITLE_LENGTH = 500


def slugify(value: str) -> str:
    normalized = unicodedata.normalize("NFKC", value).strip().lower()
    normalized = re.sub(r"[^\w\u4e00-\u9fff.-]+", "-", normalized)
    return normalized.strip("-") or "section"


def _bounded(value: str, limit: int) -> str:
    if len(value) <= limit:
        return value
    digest = sha256(value.encode("utf-8")).hexdigest()[:12]
    prefix_length = limit - len(digest) - 1
    return f"{value[:prefix_length].rstrip('-')}-{digest}"


class MarkdownNormalizer(BaseNormalizer):
    kinds = frozenset({"markdown"})

    def normalize(
        self, document: DocumentInput, context: NormalizationContext
    ) -> list[NormalizedSection]:
        content = document.content.replace("\r\n", "\n").strip()
        matches = list(_HEADING.finditer(content))
        if not matches:
            return [
                NormalizedSection(
                    anchor="document",
                    title=_bounded(document.path.rsplit("/", 1)[-1], _MAX_TITLE_LENGTH),
                    content=content,
                    metadata={
                        "kind": "markdown",
                        "path": document.path,
                        "heading_level": 0,
                        "normalization_version": "v1",
                    },
                )
            ]

        sections: list[NormalizedSection] = []
        seen: dict[str, int] = {}
        heading_stack: list[tuple[int, str]] = []
        preamble = content[: matches[0].start()].strip()
        if preamble:
            sections.append(
                NormalizedSection(
                    anchor="preamble",
                    title=_bounded(document.path.rsplit("/", 1)[-1], _MAX_TITLE_LENGTH),
                    content=preamble,
                    metadata={
                        "kind": "markdown",
                        "path": document.path,
                        "heading_level": 0,
                        "normalization_version": "v1",
                    },
                )
            )
        for index, match in enumerate(matches):
            end = matches[index + 1].start() if index + 1 < len(matches) else len(content)
            full_title = match.group(2).strip()
            title = _bounded(full_title, _MAX_TITLE_LENGTH)
            body = content[match.end() : end].strip()
            level = len(match.group(1))
            while heading_stack and heading_stack[-1][0] >= level:
                heading_stack.pop()
            heading_stack.append((level, full_title))
            heading_path = [item[1] for item in heading_stack]
            breadcrumb = " > ".join(heading_path)
            section_text = (
                f"{match.group(1)} {full_title}\n\n"
                f"Section path: {breadcrumb}\n\n{body}"
            ).strip()
            base_anchor = _bounded(slugify(full_title), _MAX_ANCHOR_LENGTH)
            occurrence = seen.get(base_anchor, 0) + 1
            seen[base_anchor] = occurrence
            anchor = _bounded(
                base_anchor if occurrence == 1 else f"{base_anchor}-{occurrence}",
                _MAX_ANCHOR_LENGTH,
            )
            sections.append(
                NormalizedSection(
                    anchor=anchor,
                    title=title,
                    content=section_text,
                    metadata={
                        "kind": "markdown",
                        "path": document.path,
                        "normalization_version": "v1",
                        "heading_level": level,
                        "heading_path": heading_path,
                        "heading_path_text": breadcrumb,
                        "section_order": index,
                    },
                )
            )
        return sections
