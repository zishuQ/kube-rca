from __future__ import annotations

from cloud_diag.ingest.normalizers import DocumentInput, NormalizationContext, default_registry


def context(path: str = "doc") -> NormalizationContext:
    return NormalizationContext(
        product="kubernetes", language="zh-CN", product_version="1.31", document_path=path
    )


def test_markdown_sections() -> None:
    document = DocumentInput(
        path="pod.md", kind="markdown", content="# 生命周期\n正文\n## 探针\nReadinessProbe 说明"
    )
    sections = default_registry().for_kind("markdown").normalize(document, context("pod.md"))
    assert [item.title for item in sections] == ["生命周期", "探针"]
    assert sections[1].anchor == "探针"
    assert sections[1].metadata["heading_path"] == ["生命周期", "探针"]
    assert "Section path: 生命周期 > 探针" in sections[1].content


def test_markdown_long_heading_is_bounded_without_losing_content() -> None:
    heading = "Long heading " + ("故障排查 " * 120)
    sections = default_registry().for_kind("markdown").normalize(
        DocumentInput(
            path="long.md",
            kind="markdown",
            content=f"# {heading}\n\nbody\n# {heading}\n\nbody 2",
        ),
        context(),
    )

    assert all(len(section.title) <= 500 for section in sections)
    assert all(len(section.anchor) <= 400 for section in sections)
    assert heading.strip() in sections[0].content


def test_kubernetes_yaml_preserves_resource_identity() -> None:
    document = DocumentInput(
        path="pod.yaml",
        kind="kubernetes_yaml",
        content="""apiVersion: v1
kind: Pod
metadata:
  name: demo
spec:
  containers:
  - name: app
    image: example/app
""",
    )
    sections = default_registry().for_kind("kubernetes_yaml").normalize(
        document, context("pod.yaml")
    )
    assert sections[0].title == "Pod/demo"
    assert sections[0].metadata["resource_kind"] == "Pod"


def test_kubernetes_yaml_preserves_unparseable_official_examples() -> None:
    document = DocumentInput(
        path="example.yaml",
        kind="kubernetes_yaml",
        content='command: ["sh", "-c", "echo \\"unterminated\\\'"]',
    )
    sections = default_registry().for_kind("kubernetes_yaml").normalize(
        document, context("example.yaml")
    )
    assert sections[0].content == document.content
    assert sections[0].metadata["parse_error"] == "ScannerError"


def test_large_kubernetes_resource_is_split_without_full_resource_duplicate() -> None:
    document = DocumentInput(
        path="deployment.yaml",
        kind="kubernetes_yaml",
        content=(
            "apiVersion: apps/v1\n"
            "kind: Deployment\n"
            "metadata:\n  name: demo\n"
            "spec:\n  template:\n    metadata:\n      labels:\n        app: demo\n"
            "    spec:\n      containers:\n"
            "      - name: app\n        image: example/app\n"
            + "        command: [\"" + ("x" * 8200) + "\"]\n"
        ),
    )
    sections = default_registry().for_kind("kubernetes_yaml").normalize(
        document, context("deployment.yaml")
    )
    assert sections[0].metadata["oversized_resource"] is True
    assert all(
        section.metadata.get("field_path") or index == 0
        for index, section in enumerate(sections)
    )
    assert sum(section.content.count("x") for section in sections) == 8201


def test_cloud_native_specialized_normalizers() -> None:
    registry = default_registry()
    dockerfile = DocumentInput(
        path="Dockerfile",
        kind="dockerfile",
        content="FROM python:3.11 AS build\nRUN echo build\nFROM scratch\nCOPY --from=build /x /x",
    )
    assert len(registry.for_kind("dockerfile").normalize(dockerfile, context())) == 2

    compose = DocumentInput(
        path="compose.yaml",
        kind="docker_compose",
        content="services:\n  api:\n    image: example/api\n",
    )
    compose_sections = registry.for_kind("docker_compose").normalize(compose, context())
    assert compose_sections[0].metadata["service"] == "api"

    helm = DocumentInput(
        path="chart/templates/deploy.yaml",
        kind="helm",
        content="image: {{ .Values.image }}",
    )
    helm_section = registry.for_kind("helm").normalize(helm, context())[0]
    assert helm_section.metadata["rendered"] is False

    events = DocumentInput(
        path="events.yaml",
        kind="events",
        content=(
            "reason: FailedScheduling\n"
            "message: 0/3 nodes are available\n"
            "involvedObject:\n  kind: Pod\n  name: demo\n"
        ),
    )
    assert "FailedScheduling" in registry.for_kind("events").normalize(events, context())[0].title

    text = DocumentInput(path="notes.txt", kind="text", content="plain text")
    text_section = registry.for_kind("text").normalize(text, context())[0]
    assert text_section.metadata["normalization_version"] == "v1"


def test_events_normalizer_accepts_multiple_yaml_documents() -> None:
    events = DocumentInput(
        path="events.yaml",
        kind="events",
        content=(
            "reason: BackOff\nmessage: restarting container\n"
            "involvedObject:\n  kind: Pod\n  name: demo\n"
            "---\n"
            "reason: NodeStatus\nmessage: MemoryPressure=False\n"
            "involvedObject:\n  kind: Node\n  name: worker-1\n"
        ),
    )

    sections = default_registry().for_kind("events").normalize(events, context())

    assert [section.title for section in sections] == [
        "Event BackOff on demo",
        "Event NodeStatus on worker-1",
    ]


def test_events_normalizer_accepts_kubectl_describe_table() -> None:
    events = DocumentInput(
        path="events.yaml",
        kind="events",
        content=(
            "Type    Reason     Age   From     Message\n"
            "Warning Unhealthy  2m    kubelet  Readiness probe failed: HTTP 503\n"
            "Warning BackOff    1m    kubelet  Back-off restarting failed container\n"
        ),
    )

    sections = default_registry().for_kind("events").normalize(events, context())

    assert [section.metadata["reason"] for section in sections] == [
        "Unhealthy",
        "BackOff",
    ]
    assert "Readiness probe failed" in sections[0].content


def test_log_windows_preserve_protected_terms() -> None:
    document = DocumentInput(
        path="pod.log",
        kind="logs",
        content=(
            "2026-01-01T00:00:00Z starting\n"
            "2026-01-01T00:00:01Z ERROR OOMKilled\n"
            "traceback line\n"
            "2026-01-01T00:00:02Z stopped"
        ),
    )
    sections = default_registry().for_kind("logs").normalize(document, context())
    assert len(sections) == 1
    assert "OOMKilled" in sections[0].content
    assert sections[0].metadata["contains_signal"] is True
