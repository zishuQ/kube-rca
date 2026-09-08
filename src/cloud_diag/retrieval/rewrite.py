from __future__ import annotations

from typing import Protocol

from cloud_native_kg_rules import deterministic_keywords
from pydantic import BaseModel, Field, ValidationError

from cloud_diag.provenance.hashing import stable_id
from cloud_diag.retrieval.models import DiagnosticIntent, QueryVariant
from cloud_diag.retrieval.query_budget import INTERNAL_QUERY_LIMIT, bound_internal_query
from cloud_diag.retrieval.terminology import MixedTokenizer, TerminologyGuard, contains_cjk


class JSONGenerator(Protocol):
    async def generate_json(self, system: str, user: str) -> dict[str, object]: ...


class _RewriteItem(BaseModel):
    query: str = Field(min_length=1, max_length=4000)
    language: str
    intent: str = "CAUSE"


class _RewriteResponse(BaseModel):
    variants: list[_RewriteItem] = Field(min_length=1, max_length=4)


_INTENTS: tuple[DiagnosticIntent, ...] = ("CAUSE", "DIAGNOSE", "REMEDIATE", "VERIFY")


class QueryRewriter:
    """Bounded multi-query expansion with stable diagnostic intent coverage."""

    def __init__(
        self,
        guard: TerminologyGuard,
        tokenizer: MixedTokenizer,
        llm: JSONGenerator | None = None,
    ) -> None:
        self.guard = guard
        self.tokenizer = tokenizer
        self.llm = llm

    async def rewrite(self, query: str, max_variants: int = 3) -> list[QueryVariant]:
        protected = self.guard.extract(query)
        variants = self.fallback(query, max_variants)
        if self.llm:
            generated = await self._llm_rewrite(query, protected, max_variants)
            if generated:
                variants = self._merge_required(query, generated, max_variants)
        return variants

    async def _llm_rewrite(
        self, query: str, protected: list[str], max_variants: int
    ) -> list[QueryVariant]:
        assert self.llm is not None
        system = (
            "You create intent-specific cloud-native troubleshooting searches. Return JSON only. "
            "Never translate or alter protected technical terms. Cover CAUSE, DIAGNOSE, "
            "REMEDIATE, then VERIFY in that order. CAUSE names possible failure mechanisms, "
            "configuration errors, or dependency problems without asserting one as fact. "
            "For Chinese input "
            "include Chinese and English "
            "official-document queries. Do not answer the question."
        )
        user = (
            f"Query: {query}\nProtected terms: {protected}\n"
            f"Return at most {max_variants} variants as "
            '{"variants":[{"query":"...","language":"zh-CN|en|mixed",'
            '"intent":"CAUSE|DIAGNOSE|REMEDIATE|VERIFY"}]}.'
        )
        try:
            payload = await self.llm.generate_json(system, user)
            parsed = _RewriteResponse.model_validate(payload)
        except (Exception, ValidationError):
            return []
        result: list[QueryVariant] = []
        for item in parsed.variants[:max_variants]:
            intent = QueryVariant.normalize_intent(item.intent)
            if intent not in _INTENTS or not self.guard.assert_preserved(query, item.query):
                continue
            language = item.language if item.language in {"zh-CN", "en", "mixed"} else "mixed"
            result.append(self._variant(item.query, language, str(intent), protected, str(intent)))
        return result

    def fallback(self, query: str, max_variants: int = 3) -> list[QueryVariant]:
        protected = self.guard.extract(query)
        is_zh = contains_cjk(query)
        aliases = self.guard.alias_terms(query)
        alias_text = " ".join(aliases)
        english_terms = " ".join(dict.fromkeys([*protected, *aliases]))
        suffixes = (
            (
                "CAUSE",
                "候选故障机制 配置错误 依赖问题 触发条件"
                if is_zh
                else (
                    "candidate failure mechanisms configuration errors dependency problems "
                    "trigger conditions"
                ),
                "zh-CN" if is_zh else "en",
            ),
            (
                "DIAGNOSE",
                "排查 诊断日志 events kubectl 检查步骤"
                if is_zh
                else "troubleshooting diagnostics logs events kubectl inspection",
                "mixed" if is_zh else "en",
            ),
            (
                "REMEDIATE",
                "Kubernetes 官方文档 修复 配置处置"
                if is_zh
                else "Kubernetes official documentation remediation repair configuration",
                "en",
            ),
            (
                "VERIFY",
                "Kubernetes 官方文档 验证 回滚 安全 回归"
                if is_zh
                else "Kubernetes official documentation verification rollback safety regression",
                "en",
            ),
        )
        result: list[QueryVariant] = []
        for intent, suffix, language in suffixes[:max_variants]:
            extras = alias_text if intent != "CAUSE" and alias_text else ""
            if language == "en" and english_terms:
                extras = f"{extras} {english_terms}".strip()
            result.append(
                self._variant(
                    bound_internal_query(
                        query,
                        protected=protected,
                        extra=f"{suffix} {extras}".strip(),
                        guard=self.guard,
                        tokenizer=self.tokenizer,
                    ),
                    language,
                    intent,
                    protected,
                    intent,
                )
            )
        return result

    def _merge_required(
        self, query: str, generated: list[QueryVariant], max_variants: int
    ) -> list[QueryVariant]:
        fallback = self.fallback(query, max_variants)
        expected_language = {item.intent: item.language for item in fallback}
        generated_by_intent = {
            item.intent: item
            for item in generated
            # Stable fallback languages guarantee Chinese/English coverage.
            if item.language == expected_language.get(item.intent)
        }
        ordered = [generated_by_intent.get(item.intent, item) for item in fallback]
        unique: list[QueryVariant] = []
        seen: set[str] = set()
        for item in ordered:
            key = item.query.casefold().strip()
            if key not in seen:
                unique.append(item)
                seen.add(key)
        return unique[:max_variants]

    @staticmethod
    def _variant(
        query: str, language: str, kind: str, protected: list[str], intent: str = "CAUSE"
    ) -> QueryVariant:
        keywords = deterministic_keywords(query)
        low_level_keywords = list(dict.fromkeys([*keywords.low_level, *protected]))
        lexical = bound_internal_query(
            query, protected=[*protected, *low_level_keywords], limit=INTERNAL_QUERY_LIMIT
        )
        semantic_suffix = {
            "CAUSE": "entities dependencies configuration and candidate failure mechanisms",
            "DIAGNOSE": "symptoms events logs diagnostic signals and inspection relationships",
            "REMEDIATE": (
                "configuration changes remediation dependencies and safe recovery relationships"
            ),
            "VERIFY": "verification rollback readiness and regression safety relationships",
        }.get(intent, "Kubernetes diagnostic relationships")
        return QueryVariant(
            id=stable_id("qv", query, language, intent, length=16),
            query=query,
            language=language,  # type: ignore[arg-type]
            kind={
                "CAUSE": "root_cause",
                "DIAGNOSE": "troubleshooting",
                "REMEDIATE": "remediation",
                "VERIFY": "verification",
            }.get(kind, kind),  # type: ignore[arg-type]
            intent=intent,  # type: ignore[arg-type]
            lexical_query=lexical[:4000],
            semantic_query=bound_internal_query(
                query, protected=protected, extra=semantic_suffix, limit=INTERNAL_QUERY_LIMIT
            ),
            protected_terms=protected,
            high_level_keywords=list(keywords.high_level),
            low_level_keywords=low_level_keywords,
        )
