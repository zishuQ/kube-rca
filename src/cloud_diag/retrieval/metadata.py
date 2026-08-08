from __future__ import annotations

import re
from dataclasses import dataclass
from importlib import import_module
from typing import Any

from cloud_diag.retrieval.terminology import TerminologyGuard

_KIND = re.compile(r"(?im)^\s*kind\s*:\s*([A-Za-z][\w./-]*)\s*$")
_RESOURCE_NAME = re.compile(r"(?im)^\s*name\s*:\s*([A-Za-z0-9][\w.-]*)\s*$")
_NAMESPACE = re.compile(r"(?im)^\s*namespace\s*:\s*([A-Za-z0-9][\w.-]*)\s*$")
_COMMAND = re.compile(r"\b(?:kubectl|kubeadm|helm)\s+[a-z][\w-]*\b")
_FLAG = re.compile(r"(?<!\w)--[a-z][\w-]*")
_SIGNALS = (
    "CrashLoopBackOff",
    "OOMKilled",
    "ImagePullBackOff",
    "ErrImagePull",
    "ReadinessProbe",
    "LivenessProbe",
    "FailedScheduling",
)
_CONFIG_KEYS = (
    "readinessProbe",
    "livenessProbe",
    "startupProbe",
    "imagePullPolicy",
    "serviceAccountName",
    "restartPolicy",
    "resources.limits",
    "resources.requests",
)

_KUBERNETES_KINDS = (
    "Pod",
    "Deployment",
    "StatefulSet",
    "DaemonSet",
    "ReplicaSet",
    "Job",
    "CronJob",
    "Service",
    "Ingress",
    "ConfigMap",
    "Secret",
    "Namespace",
    "Node",
    "PersistentVolume",
    "PersistentVolumeClaim",
    "ServiceAccount",
    "Role",
    "ClusterRole",
    "NetworkPolicy",
    "HorizontalPodAutoscaler",
    "CustomResourceDefinition",
)
_COMPONENTS = ("kubelet", "kube-proxy", "kube-apiserver", "CoreDNS", "etcd")
_TERM_ALIASES: dict[str, tuple[str, ...]] = {
    "Pod": ("Pod", "Pods", "容器组"),
    "Deployment": ("Deployment", "Deployments", "部署"),
    "StatefulSet": ("StatefulSet", "StatefulSets", "有状态副本集"),
    "DaemonSet": ("DaemonSet", "DaemonSets", "守护进程集"),
    "Service": ("Service", "Services", "服务"),
    "Namespace": ("Namespace", "Namespaces", "命名空间"),
    "Node": ("Node", "Nodes", "节点"),
    "readinessProbe": ("readinessProbe", "readiness probe", "就绪探针"),
    "livenessProbe": ("livenessProbe", "liveness probe", "存活探针"),
    "startupProbe": ("startupProbe", "startup probe", "启动探针"),
    "CrashLoopBackOff": ("CrashLoopBackOff", "崩溃循环", "容器反复重启"),
    "OOMKilled": ("OOMKilled", "内存被杀"),
    "ImagePullBackOff": ("ImagePullBackOff", "镜像拉取失败"),
    "FailedScheduling": ("FailedScheduling", "调度失败"),
}


@dataclass(frozen=True, slots=True)
class EntityMention:
    canonical_name: str
    entity_type: str
    surface_text: str
    extractor: str
    confidence: float
    start_char: int | None = None
    end_char: int | None = None


@dataclass(frozen=True, slots=True)
class EntityRelation:
    source_name: str
    source_type: str
    target_name: str
    target_type: str
    relation_type: str
    extractor: str
    confidence: float
    evidence_text: str = ""


@dataclass(frozen=True, slots=True)
class EntityExtraction:
    entities: tuple[EntityMention, ...]
    relations: tuple[EntityRelation, ...]


def _entity_type(value: str) -> str:
    folded = value.casefold()
    if folded in {item.casefold() for item in _KUBERNETES_KINDS}:
        return "kubernetes_kind"
    if folded in {item.casefold() for item in _SIGNALS} | {
        "createcontainerconfigerror",
        "evicted",
    }:
        return "diagnostic_signal"
    if folded in {item.casefold() for item in _CONFIG_KEYS}:
        return "configuration"
    if folded in {item.casefold() for item in _COMPONENTS}:
        return "component"
    return "kubernetes_term"


class HybridEntityExtractor:
    """Kubernetes rules plus a spaCy terminology ruler, without model calls."""

    version = "hybrid-kubernetes-v1"

    def __init__(self, terminology: TerminologyGuard | None = None) -> None:
        term_aliases = {key: list(value) for key, value in _TERM_ALIASES.items()}
        for kind in _KUBERNETES_KINDS:
            term_aliases.setdefault(kind, [kind])
        for component in _COMPONENTS:
            term_aliases.setdefault(component, [component])
        for signal in _SIGNALS:
            term_aliases.setdefault(signal, [signal])
        for key in _CONFIG_KEYS:
            term_aliases.setdefault(key, [key])
        if terminology is not None:
            for term in terminology.protected_terms:
                term_aliases.setdefault(term, [term])
            known = {name.casefold(): name for name in term_aliases}
            for phrase, aliases in terminology.aliases.items():
                canonical = next(
                    (known[item.casefold()] for item in aliases if item.casefold() in known),
                    aliases[0] if aliases else phrase,
                )
                term_aliases.setdefault(canonical, [canonical]).append(phrase)
        self._term_aliases = {
            canonical: tuple(dict.fromkeys(aliases))
            for canonical, aliases in term_aliases.items()
        }
        self._nlp = self._build_spacy_pipeline()

    @property
    def backend(self) -> str:
        return "spacy_entity_ruler" if self._nlp is not None else "rule_fallback"

    def _build_spacy_pipeline(self) -> Any | None:
        try:
            spacy = import_module("spacy")
        except ImportError:
            return None
        nlp = spacy.blank("xx")
        ruler = nlp.add_pipe(
            "entity_ruler",
            config={"phrase_matcher_attr": "LOWER", "overwrite_ents": True},
        )
        patterns = [
            {
                "label": _entity_type(canonical),
                "pattern": alias,
                "id": canonical,
            }
            for canonical, aliases in self._term_aliases.items()
            for alias in aliases
            if alias.strip()
        ]
        ruler.add_patterns(patterns)
        return nlp

    def extract(
        self,
        text: str,
        title: str = "",
        metadata: dict[str, Any] | None = None,
    ) -> EntityExtraction:
        metadata = metadata or {}
        haystack = f"{title}\n{text}"
        mentions: dict[tuple[str, str], EntityMention] = {}

        def add(mention: EntityMention) -> None:
            marker = (mention.canonical_name.casefold(), mention.entity_type)
            current = mentions.get(marker)
            if current is None or mention.confidence > current.confidence:
                mentions[marker] = mention

        for item in extract_kubernetes_entities(text, title):
            add(
                EntityMention(
                    canonical_name=item["entity_name"],
                    entity_type=item["entity_type"],
                    surface_text=item["entity_name"],
                    extractor="deterministic",
                    confidence=0.94,
                )
            )

        structured = (
            (metadata.get("resource_kind"), "kubernetes_kind"),
            (metadata.get("resource_name"), "resource_name"),
        )
        for raw_value, entity_kind in structured:
            value = str(raw_value or "").strip()
            if value:
                add(
                    EntityMention(
                        canonical_name=value,
                        entity_type=entity_kind,
                        surface_text=value,
                        extractor="structured_metadata",
                        confidence=1.0,
                    )
                )

        resource_metadata = metadata.get("metadata")
        if isinstance(resource_metadata, dict):
            namespace = str(resource_metadata.get("namespace") or "").strip()
            if namespace:
                add(
                    EntityMention(
                        canonical_name=namespace,
                        entity_type="namespace",
                        surface_text=namespace,
                        extractor="structured_metadata",
                        confidence=1.0,
                    )
                )

        if self._nlp is not None:
            document = self._nlp(haystack)
            for entity in document.ents:
                canonical = entity.ent_id_ or entity.text
                add(
                    EntityMention(
                        canonical_name=canonical,
                        entity_type=entity.label_,
                        surface_text=entity.text,
                        extractor="spacy_entity_ruler",
                        confidence=0.9,
                        start_char=entity.start_char,
                        end_char=entity.end_char,
                    )
                )

        # The multilingual blank tokenizer does not split every Chinese
        # sentence. Match configured CJK aliases directly as a deterministic
        # supplement while retaining spaCy for token-aware terminology.
        for canonical, aliases in self._term_aliases.items():
            for alias in aliases:
                if not any("\u3400" <= char <= "\u9fff" for char in alias):
                    continue
                start = haystack.find(alias)
                if start >= 0:
                    add(
                        EntityMention(
                            canonical_name=canonical,
                            entity_type=_entity_type(canonical),
                            surface_text=alias,
                            extractor="cjk_alias_rule",
                            confidence=0.9,
                            start_char=start,
                            end_char=start + len(alias),
                        )
                    )

        entities = tuple(mentions.values())[:48]
        relations = self._relations(entities, title, metadata)
        return EntityExtraction(entities=entities, relations=relations)

    @staticmethod
    def _relations(
        entities: tuple[EntityMention, ...],
        title: str,
        metadata: dict[str, Any],
    ) -> tuple[EntityRelation, ...]:
        by_type: dict[str, list[EntityMention]] = {}
        for entity in entities:
            by_type.setdefault(entity.entity_type, []).append(entity)
        kinds = by_type.get("kubernetes_kind", [])
        names = by_type.get("resource_name", [])
        namespaces = by_type.get("namespace", [])
        configurations = by_type.get("configuration", [])
        signals = by_type.get("diagnostic_signal", [])
        commands = by_type.get("command", [])

        # Only bind a name to a kind when the normalizer supplied both fields,
        # or when the section has exactly one unambiguous pair.
        structured_kind = str(metadata.get("resource_kind") or "").strip()
        structured_name = str(metadata.get("resource_name") or "").strip()
        if structured_kind and structured_name:
            kinds = [item for item in kinds if item.canonical_name == structured_kind]
            names = [item for item in names if item.canonical_name == structured_name]
        elif len(kinds) != 1 or len(names) != 1:
            names = []

        relations: list[EntityRelation] = []
        if kinds and names:
            resource = names[0]
            kind = kinds[0]
            relations.append(
                EntityRelation(
                    resource.canonical_name,
                    resource.entity_type,
                    kind.canonical_name,
                    kind.entity_type,
                    "RESOURCE_IS_KIND",
                    "structured_rule",
                    1.0 if structured_kind else 0.95,
                    title[:240],
                )
            )
            for namespace in namespaces[:1]:
                relations.append(
                    EntityRelation(
                        resource.canonical_name,
                        resource.entity_type,
                        namespace.canonical_name,
                        namespace.entity_type,
                        "RESOURCE_IN_NAMESPACE",
                        "structured_rule",
                        0.98,
                        title[:240],
                    )
                )
            for configuration in configurations[:8]:
                relations.append(
                    EntityRelation(
                        resource.canonical_name,
                        resource.entity_type,
                        configuration.canonical_name,
                        configuration.entity_type,
                        "RESOURCE_HAS_CONFIGURATION",
                        "structured_rule",
                        0.92,
                        title[:240],
                    )
                )
            for signal in signals[:8]:
                relations.append(
                    EntityRelation(
                        signal.canonical_name,
                        signal.entity_type,
                        resource.canonical_name,
                        resource.entity_type,
                        "ERROR_AFFECTS_RESOURCE",
                        "structured_rule",
                        0.9,
                        title[:240],
                    )
                )
        if len(kinds) == 1:
            for command in commands[:4]:
                relations.append(
                    EntityRelation(
                        command.canonical_name,
                        command.entity_type,
                        kinds[0].canonical_name,
                        kinds[0].entity_type,
                        "COMMAND_OPERATES_ON_KIND",
                        "command_rule",
                        0.86,
                        title[:240],
                    )
                )
        unique = {
            (
                relation.source_name.casefold(),
                relation.source_type,
                relation.target_name.casefold(),
                relation.target_type,
                relation.relation_type,
            ): relation
            for relation in relations
        }
        return tuple(unique.values())[:24]


def extract_kubernetes_entities(text: str, title: str = "") -> list[dict[str, str]]:
    """Extract high-signal Kubernetes entities without an LLM call.

    This intentionally extracts identifiers and diagnostic signals rather than
    inventing descriptions. The result is suitable for graph labels and query
    expansion, while the original section remains the source of truth.
    """
    values: list[tuple[str, str]] = []
    for kind in _KIND.findall(text):
        values.append((kind, "kubernetes_kind"))
    for name in _RESOURCE_NAME.findall(text):
        values.append((name, "resource_name"))
    for namespace in _NAMESPACE.findall(text):
        values.append((namespace, "namespace"))
    values.extend((value, "command") for value in _COMMAND.findall(text))
    values.extend((value, "config_flag") for value in _FLAG.findall(text))
    haystack = f"{title}\n{text}"
    for signal in _SIGNALS:
        if signal.casefold() in haystack.casefold():
            values.append((signal, "diagnostic_signal"))
    for key in _CONFIG_KEYS:
        if key.casefold() in haystack.casefold():
            values.append((key, "configuration"))
    seen: set[tuple[str, str]] = set()
    entities: list[dict[str, str]] = []
    for value, entity_type in values:
        normalized = value.strip()
        marker = (normalized.casefold(), entity_type)
        if not normalized or marker in seen:
            continue
        seen.add(marker)
        entities.append(
            {
                "entity_name": normalized,
                "entity_type": entity_type,
                "description": "Rule-extracted identifier or diagnostic signal",
                "source": "deterministic",
            }
        )
    return entities[:24]
