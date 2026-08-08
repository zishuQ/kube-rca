from cloud_diag.ingest.normalizers.base import (
    DocumentInput,
    NormalizationContext,
    NormalizerRegistry,
    PlainTextNormalizer,
)
from cloud_diag.ingest.normalizers.docker import DockerNormalizer
from cloud_diag.ingest.normalizers.events import EventsNormalizer
from cloud_diag.ingest.normalizers.helm import HelmNormalizer
from cloud_diag.ingest.normalizers.kubernetes_yaml import KubernetesYamlNormalizer
from cloud_diag.ingest.normalizers.logs import LogsNormalizer
from cloud_diag.ingest.normalizers.markdown import MarkdownNormalizer


def default_registry() -> NormalizerRegistry:
    return NormalizerRegistry(
        [
            MarkdownNormalizer(),
            KubernetesYamlNormalizer(),
            HelmNormalizer(),
            DockerNormalizer(),
            EventsNormalizer(),
            LogsNormalizer(),
            PlainTextNormalizer(),
        ]
    )


__all__ = ["DocumentInput", "NormalizationContext", "NormalizerRegistry", "default_registry"]

