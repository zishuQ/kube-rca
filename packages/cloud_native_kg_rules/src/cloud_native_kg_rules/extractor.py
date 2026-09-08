"""spaCy EntityRuler plus deterministic Kubernetes graph extraction rules."""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Mapping, Sequence
from functools import lru_cache
from hashlib import sha256
from typing import Any, cast

import spacy
from spacy.pipeline import EntityRuler

from cloud_native_kg_rules.types import (
    ENTITY_TYPES,
    RELATION_TYPES,
    LightRAGChunkResults,
    LightRAGEdgeMap,
    LightRAGNodeMap,
    RuleEntity,
    RuleExtraction,
    RuleRelation,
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
    "RoleBinding",
    "ClusterRoleBinding",
    "NetworkPolicy",
    "HorizontalPodAutoscaler",
    "CustomResourceDefinition",
)
_SIGNALS = (
    "CrashLoopBackOff",
    "OOMKilled",
    "ImagePullBackOff",
    "ErrImagePull",
    "CreateContainerConfigError",
    "FailedScheduling",
    "Evicted",
    "Pending",
    "BackOff",
    "Unhealthy",
)
_COMPONENTS = (
    "kubelet",
    "kube-proxy",
    "kube-apiserver",
    "kube-controller-manager",
    "kube-scheduler",
    "CoreDNS",
    "etcd",
    "containerd",
    "CRI-O",
)
_CONFIGURATIONS = (
    "readinessProbe",
    "livenessProbe",
    "startupProbe",
    "imagePullPolicy",
    "serviceAccountName",
    "restartPolicy",
    "resources.limits",
    "resources.requests",
    "nodeSelector",
    "tolerations",
    "affinity",
    "securityContext",
    "image",
    "command",
    "args",
    "env",
    "volumeMounts",
)
_CONCEPTS = (
    "image pull",
    "memory limit",
    "resource request",
    "readiness probe",
    "liveness probe",
    "startup probe",
    "scheduling",
    "RBAC",
    "network policy",
    "service endpoint",
    "DNS",
    "init container",
)

_ALIASES: dict[str, tuple[str, ...]] = {
    "CrashLoopBackOff": (
        "CrashLoopBackOff",
        "container restart back-off",
        "\u5d29\u6e83\u5faa\u73af",
        "\u5bb9\u5668\u53cd\u590d\u91cd\u542f",
    ),
    "OOMKilled": (
        "OOMKilled",
        "out of memory",
        "\u5185\u5b58\u4e0d\u8db3",
        "\u5185\u5b58\u88ab\u6740",
    ),
    "ImagePullBackOff": (
        "ImagePullBackOff",
        "\u955c\u50cf\u62c9\u53d6\u5931\u8d25",
    ),
    "FailedScheduling": (
        "FailedScheduling",
        "\u8c03\u5ea6\u5931\u8d25",
    ),
    "Evicted": ("Evicted", "\u9a71\u9010"),
    "readinessProbe": (
        "readinessProbe",
        "readiness probe",
        "\u5c31\u7eea\u63a2\u9488",
    ),
    "livenessProbe": (
        "livenessProbe",
        "liveness probe",
        "\u5b58\u6d3b\u63a2\u9488",
    ),
    "startupProbe": ("startupProbe", "startup probe", "\u542f\u52a8\u63a2\u9488"),
}

_COMMAND = re.compile(
    r"(?im)(?:^|[`\s])((?:kubectl|kubeadm|helm)\s+[a-z][\w-]*(?:\s+[^\n`]{0,140})?)"
)
_FLAG = re.compile(r"(?<![\w-])(--[a-z][\w-]*(?:=[^\s,`]+)?)", re.IGNORECASE)
_RESOURCE_REF = re.compile(
    r"\b("
    + "|".join(re.escape(kind) for kind in _KUBERNETES_KINDS)
    + r")s?\s*/\s*([a-z0-9][a-z0-9.-]*)",
    re.IGNORECASE,
)
_NAMESPACE_FLAG = re.compile(r"(?:--namespace|-n)\s*=?\s*([a-z0-9][a-z0-9.-]*)", re.IGNORECASE)
_NAMESPACE_TEXT = re.compile(r"\bnamespace\s+([a-z0-9][a-z0-9.-]*)", re.IGNORECASE)
_YAML_KEY = re.compile(r"^\s*([A-Za-z][\w.-]*)\s*:")
_YAML_KIND = re.compile(r"^\s*kind\s*:\s*([A-Za-z][\w./-]*)\s*$", re.IGNORECASE)
_YAML_METADATA = re.compile(r"^(\s*)metadata\s*:\s*(?:#.*)?$", re.IGNORECASE)
_YAML_NAME = re.compile(r"^\s*name\s*:\s*([A-Za-z0-9][\w.-]*)\s*$", re.IGNORECASE)
_YAML_NAMESPACE = re.compile(r"^\s*namespace\s*:\s*([A-Za-z0-9][\w.-]*)\s*$", re.IGNORECASE)
_ASCII_TOKEN = re.compile(r"[A-Za-z][A-Za-z0-9_.:/@+-]*")
_CJK_RUN = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]+")
_SENSITIVE_FLAG_VALUE = re.compile(
    r"(?i)(--(?:token|password|passwd|secret|api[-_]?key|auth-provider-arg))"
    r"(?:=[^\s,`]+)",
)
_MAX_ENTITY_NAME_CHARS = 256
_MAX_ENTITY_NAME_BYTES = 512


def _bounded_entity_name(value: str) -> str:
    """Keep graph identifiers bounded and avoid persisting credential values."""

    name = " ".join(value.strip().split())
    name = _SENSITIVE_FLAG_VALUE.sub(r"\1", name)
    if len(name) <= _MAX_ENTITY_NAME_CHARS and len(name.encode("utf-8")) <= _MAX_ENTITY_NAME_BYTES:
        return name

    digest = sha256(name.encode("utf-8")).hexdigest()[:12]
    suffix = f"~{digest}"
    prefix_bytes = _MAX_ENTITY_NAME_BYTES - len(suffix.encode("utf-8"))
    prefix = name.encode("utf-8")[:prefix_bytes].decode("utf-8", errors="ignore")
    bounded = f"{prefix}{suffix}"
    # The storage contract is character-bounded as well as byte-bounded.
    return bounded[:_MAX_ENTITY_NAME_CHARS]


def _kind_canonical(value: str) -> str | None:
    folded = value.casefold().rstrip("s")
    for kind in _KUBERNETES_KINDS:
        if kind.casefold() == folded:
            return kind
    return None


def _term_type(value: str) -> str | None:
    folded = value.casefold()
    if _kind_canonical(value) is not None:
        return "resource_kind"
    if any(value.casefold() == signal.casefold() for signal in _SIGNALS):
        return "diagnostic_signal"
    if any(value.casefold() == component.casefold() for component in _COMPONENTS):
        return "component"
    if any(value.casefold() == config.casefold() for config in _CONFIGURATIONS):
        return "configuration"
    if any(value.casefold() == concept.casefold() for concept in _CONCEPTS):
        return "concept"
    for canonical, aliases in _ALIASES.items():
        if any(folded == alias.casefold() for alias in aliases):
            return _term_type(canonical)
    return None


def _canonical_term(value: str) -> str:
    for terms in (_KUBERNETES_KINDS, _SIGNALS, _COMPONENTS, _CONFIGURATIONS, _CONCEPTS):
        for term in terms:
            if term.casefold() == value.casefold():
                return term
    for canonical, aliases in _ALIASES.items():
        if any(value.casefold() == alias.casefold() for alias in aliases):
            return canonical
    return value.strip()


def _description(name: str, entity_type: str) -> str:
    return f"Rule-extracted {entity_type}: {name}."


class KubernetesRuleExtractor:
    """spaCy terminology matching plus Kubernetes YAML, log, and command rules."""

    version = "spacy-kubernetes-rules-v1"

    def __init__(self) -> None:
        self._nlp = self._build_spacy_pipeline()

    @property
    def backend(self) -> str:
        return "spacy_entity_ruler"

    def _build_spacy_pipeline(self) -> Any:
        nlp = spacy.blank("xx")
        ruler = cast(
            EntityRuler,
            nlp.add_pipe(
                "entity_ruler",
                config={"phrase_matcher_attr": "LOWER", "overwrite_ents": True},
            ),
        )
        terms: list[tuple[str, str]] = []
        terms.extend((item, "resource_kind") for item in _KUBERNETES_KINDS)
        terms.extend((item, "diagnostic_signal") for item in _SIGNALS)
        terms.extend((item, "component") for item in _COMPONENTS)
        terms.extend((item, "configuration") for item in _CONFIGURATIONS)
        terms.extend((item, "concept") for item in _CONCEPTS)
        for canonical, aliases in _ALIASES.items():
            entity_type = _term_type(canonical)
            if entity_type is not None:
                terms.extend((alias, entity_type) for alias in aliases)
        ruler.add_patterns(
            [
                {"label": entity_type, "pattern": value, "id": _canonical_term(value)}
                for value, entity_type in terms
                if value.strip()
            ]
        )
        return nlp

    def extract(self, text: str, *, title: str = "") -> RuleExtraction:
        """Extract stable entities and typed relations from a single chunk."""

        haystack = f"{title}\n{text}" if title else text
        entities: dict[tuple[str, str], RuleEntity] = {}

        def add(name: str, entity_type: str, confidence: float, extractor: str) -> None:
            canonical = _bounded_entity_name(_canonical_term(name))
            if not canonical or entity_type not in ENTITY_TYPES:
                return
            key = (canonical.casefold(), entity_type)
            candidate = RuleEntity(
                name=canonical,
                entity_type=entity_type,
                description=_description(canonical, entity_type),
                confidence=confidence,
                extractor=extractor,
            )
            previous = entities.get(key)
            if previous is None or candidate.confidence > previous.confidence:
                entities[key] = candidate

        resource_records = _extract_manifest_resources(text)
        for kind, name, namespace in resource_records:
            if kind:
                add(kind, "resource_kind", 1.0, "yaml_rule")
            if name:
                add(name, "resource_name", 1.0, "yaml_rule")
            if namespace:
                add(namespace, "namespace", 1.0, "yaml_rule")

        document = self._nlp(haystack)
        for match in document.ents:
            canonical = match.ent_id_ or _canonical_term(match.text)
            add(canonical, match.label_, 0.92, "spacy_entity_ruler")

        for kind, name in _RESOURCE_REF.findall(haystack):
            canonical_kind = _kind_canonical(kind)
            if canonical_kind:
                add(canonical_kind, "resource_kind", 0.96, "resource_reference_rule")
                add(name, "resource_name", 0.96, "resource_reference_rule")
                resource_records.append((canonical_kind, name, None))

        for command in _COMMAND.findall(haystack):
            normalized = " ".join(command.split()).strip("` ")
            if normalized:
                add(normalized[:180], "command", 0.96, "command_rule")
        for flag in _FLAG.findall(haystack):
            add(flag, "configuration", 0.84, "flag_rule")
        for namespace in _NAMESPACE_FLAG.findall(haystack):
            add(namespace, "namespace", 0.94, "namespace_rule")
        for namespace in _NAMESPACE_TEXT.findall(haystack):
            add(namespace, "namespace", 0.82, "namespace_text_rule")
        for line in text.splitlines():
            key_match = _YAML_KEY.match(line)
            if not key_match:
                continue
            canonical = _canonical_term(key_match.group(1))
            if _term_type(canonical) == "configuration":
                add(canonical, "configuration", 0.9, "yaml_configuration_rule")

        ordered_entities = tuple(
            sorted(entities.values(), key=lambda item: (item.entity_type, item.name.casefold()))
        )
        relations = self._relations(ordered_entities, resource_records)
        return RuleExtraction(entities=ordered_entities, relations=relations)

    def _relations(
        self,
        entities: Sequence[RuleEntity],
        resource_records: Sequence[tuple[str | None, str | None, str | None]],
    ) -> tuple[RuleRelation, ...]:
        by_type: dict[str, list[RuleEntity]] = defaultdict(list)
        by_name_type = {(item.name.casefold(), item.entity_type): item for item in entities}
        for item in entities:
            by_type[item.entity_type].append(item)

        relations: dict[tuple[str, str, str], RuleRelation] = {}

        def add(
            source: RuleEntity,
            target: RuleEntity,
            relation_type: str,
            confidence: float,
        ) -> None:
            if (
                source.name.casefold() == target.name.casefold()
                or relation_type not in RELATION_TYPES
            ):
                return
            key = (source.name.casefold(), target.name.casefold(), relation_type)
            relation = RuleRelation(
                source=source.name,
                source_type=source.entity_type,
                target=target.name,
                target_type=target.entity_type,
                relation_type=relation_type,
                description=f"{source.name} {relation_type} {target.name}.",
                confidence=confidence,
                extractor="spacy_rules",
            )
            previous = relations.get(key)
            if previous is None or relation.confidence > previous.confidence:
                relations[key] = relation

        resource_names = by_type["resource_name"]
        resource_kinds = by_type["resource_kind"]
        namespaces = by_type["namespace"]
        configurations = by_type["configuration"]
        signals = by_type["diagnostic_signal"]
        components = by_type["component"]
        commands = by_type["command"]
        concepts = by_type["concept"]

        paired_resources: list[tuple[RuleEntity, RuleEntity, RuleEntity | None]] = []
        for kind_name, resource_name, namespace_name in resource_records:
            if not kind_name or not resource_name:
                continue
            resource = by_name_type.get((resource_name.casefold(), "resource_name"))
            kind = by_name_type.get((kind_name.casefold(), "resource_kind"))
            namespace = (
                by_name_type.get((namespace_name.casefold(), "namespace"))
                if namespace_name
                else None
            )
            if resource and kind:
                paired_resources.append((resource, kind, namespace))
        if not paired_resources and len(resource_names) == 1 and len(resource_kinds) == 1:
            namespace = namespaces[0] if len(namespaces) == 1 else None
            paired_resources.append((resource_names[0], resource_kinds[0], namespace))

        for resource, kind, namespace in paired_resources:
            add(resource, kind, "RESOURCE_IS_KIND", 1.0)
            if namespace:
                add(resource, namespace, "RESOURCE_IN_NAMESPACE", 1.0)
            for configuration in configurations[:8]:
                add(resource, configuration, "HAS_CONFIGURATION", 0.92)
            for signal in signals[:8]:
                add(resource, signal, "EMITS_SIGNAL", 0.84)
                add(signal, resource, "AFFECTS", 0.9)
            for concept in concepts[:6]:
                add(resource, concept, "REQUIRES", 0.76)
            for command in commands[:4]:
                add(command, resource, "REQUIRES", 0.86)
                for signal in signals[:8]:
                    add(signal, command, "RESOLVED_BY", 0.82)

        for component in components:
            for signal in signals[:8]:
                add(component, signal, "EMITS_SIGNAL", 0.9)
                add(signal, component, "AFFECTS", 0.88)
            for concept in concepts[:6]:
                add(component, concept, "REQUIRES", 0.72)
        for signal in signals:
            for command in commands[:4]:
                add(signal, command, "RESOLVED_BY", 0.8)

        return tuple(
            sorted(
                relations.values(),
                key=lambda item: (
                    item.relation_type,
                    item.source.casefold(),
                    item.target.casefold(),
                ),
            )
        )

    async def extract_lightrag_chunks(
        self,
        *,
        chunks: Mapping[str, Mapping[str, Any]],
        global_config: Mapping[str, Any],
        **_: object,
    ) -> LightRAGChunkResults:
        """Formal LightRAG extraction strategy preserving native provenance."""

        del global_config
        results: LightRAGChunkResults = []
        ordered_chunks = sorted(
            chunks.items(),
            key=lambda item: (int(item[1].get("chunk_order_index", 0)), item[0]),
        )
        for chunk_id, chunk in ordered_chunks:
            content = str(chunk.get("content") or "")
            file_path = str(chunk.get("file_path") or "unknown_source")
            title = _heading_text(chunk.get("heading"))
            extraction = self.extract(content, title=title)
            nodes: LightRAGNodeMap = defaultdict(list)
            edges: LightRAGEdgeMap = defaultdict(list)
            for entity in extraction.entities:
                nodes[entity.name].append(
                    {
                        "entity_name": entity.name,
                        "entity_type": entity.entity_type,
                        "description": entity.description,
                        "source_id": chunk_id,
                        "file_path": file_path,
                        "timestamp": 0,
                        "extractor": entity.extractor,
                        "confidence": entity.confidence,
                    }
                )
            for relation in extraction.relations:
                edges[(relation.source, relation.target)].append(
                    {
                        "src_id": relation.source,
                        "tgt_id": relation.target,
                        "relation_type": relation.relation_type,
                        "weight": relation.confidence,
                        "description": relation.description,
                        "keywords": relation.relation_type,
                        "source_id": chunk_id,
                        "file_path": file_path,
                        "timestamp": 0,
                        "extractor": relation.extractor,
                    }
                )
            results.append((dict(nodes), dict(edges)))
        return results


def _heading_text(value: object) -> str:
    if not isinstance(value, Mapping):
        return ""
    return str(value.get("heading") or value.get("title") or "").strip()


def _extract_manifest_resources(text: str) -> list[tuple[str | None, str | None, str | None]]:
    """Read simple Kubernetes YAML metadata without relying on PyYAML shape quirks."""

    records: list[list[str | None]] = []
    current_kind: str | None = None
    metadata_indent: int | None = None
    metadata_name: str | None = None
    metadata_namespace: str | None = None

    def finish() -> None:
        nonlocal current_kind, metadata_name, metadata_namespace, metadata_indent
        if current_kind or metadata_name or metadata_namespace:
            records.append([current_kind, metadata_name, metadata_namespace])
        current_kind = None
        metadata_name = None
        metadata_namespace = None
        metadata_indent = None

    for raw_line in [*text.splitlines(), "---"]:
        stripped = raw_line.strip()
        if stripped == "---":
            finish()
            continue
        kind_match = _YAML_KIND.match(raw_line)
        if kind_match:
            if current_kind or metadata_name or metadata_namespace:
                finish()
            current_kind = _kind_canonical(kind_match.group(1)) or kind_match.group(1).strip()
            continue
        metadata_match = _YAML_METADATA.match(raw_line)
        if metadata_match:
            metadata_indent = len(metadata_match.group(1).expandtabs(2))
            continue
        indent = len(raw_line) - len(raw_line.lstrip(" \t"))
        if metadata_indent is not None and stripped and indent <= metadata_indent:
            metadata_indent = None
        if metadata_indent is None:
            continue
        name_match = _YAML_NAME.match(raw_line)
        if name_match:
            metadata_name = name_match.group(1).strip()
            continue
        namespace_match = _YAML_NAMESPACE.match(raw_line)
        if namespace_match:
            metadata_namespace = namespace_match.group(1).strip()

    return [(record[0], record[1], record[2]) for record in records]


@lru_cache(maxsize=1)
def default_extractor() -> KubernetesRuleExtractor:
    """Reuse one blank spaCy pipeline per process without a model download."""

    return KubernetesRuleExtractor()


async def spacy_rules_extraction_strategy(**kwargs: object) -> LightRAGChunkResults:
    """Convenient module-level strategy entry point for LightRAG registration."""

    chunks = kwargs.get("chunks")
    global_config = kwargs.get("global_config")
    if not isinstance(chunks, Mapping) or not isinstance(global_config, Mapping):
        raise TypeError(
            "spacy_rules extraction strategy requires chunks and global_config mappings"
        )
    return await default_extractor().extract_lightrag_chunks(
        chunks=chunks,
        global_config=global_config,
    )


def lexical_tokens(text: str) -> list[str]:
    """Return stable code-aware tokens used by the keyword fallback."""

    tokens = [match.group(0) for match in _ASCII_TOKEN.finditer(text)]
    tokens.extend(match.group(0) for match in _CJK_RUN.finditer(text))
    return tokens
