from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import urlparse

from cloud_diag.provenance.models import SourceDescriptor


@dataclass(frozen=True, slots=True)
class OfficialSourceRule:
    canonical_hosts: tuple[str, ...]
    repository_prefixes: tuple[str, ...]


DEFAULT_OFFICIAL_SOURCE_RULES: dict[str, OfficialSourceRule] = {
    "kubernetes": OfficialSourceRule(
        # The corpus includes the repository LICENSE alongside docs/examples.
        canonical_hosts=("kubernetes.io", "github.com"),
        repository_prefixes=("https://github.com/kubernetes/",),
    ),
    "helm": OfficialSourceRule(
        canonical_hosts=("helm.sh",),
        repository_prefixes=("https://github.com/helm/",),
    ),
    "docker": OfficialSourceRule(
        canonical_hosts=("docs.docker.com",),
        repository_prefixes=("https://github.com/docker/",),
    ),
}


class OfficialSourcePolicy:
    def __init__(
        self, rules: dict[str, OfficialSourceRule] | None = None
    ) -> None:
        self.rules = rules or DEFAULT_OFFICIAL_SOURCE_RULES

    def validate(self, source: SourceDescriptor) -> None:
        if source.source_tier != "official":
            return
        rule = self.rules.get(source.product)
        if not rule:
            raise ValueError(f"No official source allowlist exists for product: {source.product}")
        hostname = (urlparse(source.canonical_url).hostname or "").lower()
        if not any(
            hostname == host or hostname.endswith(f".{host}")
            for host in rule.canonical_hosts
        ):
            raise ValueError(
                f"Canonical URL host is not allowlisted as official for {source.product}"
            )
        if not any(source.repository_url.startswith(prefix) for prefix in rule.repository_prefixes):
            raise ValueError(
                f"Repository URL is not allowlisted as official for {source.product}"
            )
