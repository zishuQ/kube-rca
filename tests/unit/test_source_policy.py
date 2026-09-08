from __future__ import annotations

import pytest

from cloud_diag.provenance.models import SourceDescriptor
from cloud_diag.provenance.policy import OfficialSourcePolicy


def source(url: str, repository: str, tier: str = "official") -> SourceDescriptor:
    return SourceDescriptor(
        canonical_url=url,
        repository_url=repository,
        product="kubernetes",
        source_tier=tier,  # type: ignore[arg-type]
        language="en",
        product_version="1.31",
        commit_sha="a" * 40,
        license_id="CC-BY-4.0",
        license_url="https://github.com/kubernetes/website/blob/main/LICENSE",
        content_sha256="b" * 64,
    )


def test_official_source_policy_accepts_kubernetes_and_rejects_impersonation() -> None:
    policy = OfficialSourcePolicy()
    policy.validate(
        source(
            "https://kubernetes.io/docs/pods/",
            "https://github.com/kubernetes/website",
        )
    )
    with pytest.raises(ValueError, match="not allowlisted"):
        policy.validate(
            source(
                "https://kubernetes.example.com/docs/pods/",
                "https://github.com/attacker/fake-docs",
            )
        )


def test_official_kubernetes_license_may_use_repository_canonical_url() -> None:
    OfficialSourcePolicy().validate(
        source(
            "https://github.com/kubernetes/website/blob/HEAD/LICENSE",
            "https://github.com/kubernetes/website.git",
        )
    )


def test_curated_source_does_not_claim_official_status() -> None:
    OfficialSourcePolicy().validate(
        source(
            "https://internal.example.com/runbook",
            "https://internal.example.com/repository",
            tier="curated",
        )
    )
