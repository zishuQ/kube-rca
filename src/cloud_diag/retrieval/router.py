from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, Field

_EXACT_SIGNAL = re.compile(
    r"CrashLoopBackOff|OOMKilled|ReadinessProbe|LivenessProbe|ImagePullBackOff|"
    r"ErrImagePull|FailedScheduling",
    re.IGNORECASE,
)
_CROSS_LAYER = re.compile(
    r"Service|Ingress|Deployment|StatefulSet|DaemonSet|network|storage|"
    r"服务|入口|部署|有状态|网络|存储|镜像|探针",
    re.IGNORECASE,
)


class RouteDecision(BaseModel):
    depth: Literal["fast", "deep"]
    reason_codes: list[str] = Field(default_factory=list)


class DepthRouter:
    def decide(self, question: str, artifact_kinds: list[str]) -> RouteDecision:
        reasons: list[str] = []
        if len(set(artifact_kinds)) >= 2:
            reasons.append("MULTI_ARTIFACT")
        if len(_CROSS_LAYER.findall(question)) >= 2:
            reasons.append("CROSS_LAYER")
        if len(question) > 500:
            reasons.append("LONG_QUERY")
        if any(token in question for token in ("同时", "间歇", "偶发", "为什么", "根因", "链路")):
            reasons.append("COMPLEX_INTENT")
        if reasons:
            return RouteDecision(depth="deep", reason_codes=reasons)
        if _EXACT_SIGNAL.search(question):
            return RouteDecision(depth="fast", reason_codes=["EXACT_SIGNAL"])
        return RouteDecision(depth="fast", reason_codes=["DEFAULT_FAST"])
