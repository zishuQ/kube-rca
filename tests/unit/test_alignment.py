from __future__ import annotations

from cloud_diag.ingest.alignment import AlignmentService
from cloud_diag.provenance.models import NormalizedSection, SourceDescriptor


def descriptor(language: str, url: str) -> SourceDescriptor:
    return SourceDescriptor(
        canonical_url=url,
        repository_url="https://github.com/kubernetes/website",
        product="kubernetes",
        source_tier="official",
        language=language,  # type: ignore[arg-type]
        product_version="1.31",
        commit_sha="a" * 40,
        license_id="CC-BY-4.0",
        license_url="https://github.com/kubernetes/website/blob/main/LICENSE",
        content_sha256="b" * 64,
        metadata={
            "alignment_key": "pod-lifecycle",
            "section_alignment": {
                "container-restarts": "container-restarts",
                "容器重启": "container-restarts",
            },
        },
    )


def test_explicit_bilingual_sections_share_alignment_id() -> None:
    service = AlignmentService()
    en = service.decorate(
        descriptor("en", "https://kubernetes.io/docs/pod-lifecycle/"),
        [NormalizedSection(anchor="container-restarts", title="Restarts", content="English")],
    )[0]
    zh = service.decorate(
        descriptor("zh-CN", "https://kubernetes.io/zh-cn/docs/pod-lifecycle/"),
        [NormalizedSection(anchor="容器重启", title="容器重启", content="中文")],
    )[0]
    assert en.alignment_group_id == zh.alignment_group_id
    assert en.alignment_section_id == zh.alignment_section_id
    assert en.alignment_confidence == 1.0

