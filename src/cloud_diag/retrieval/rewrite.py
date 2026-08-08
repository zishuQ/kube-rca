from __future__ import annotations

from typing import Protocol

from pydantic import BaseModel, Field, ValidationError

from cloud_diag.provenance.hashing import stable_id
from cloud_diag.retrieval.models import QueryVariant
from cloud_diag.retrieval.terminology import MixedTokenizer, TerminologyGuard, contains_cjk


class JSONGenerator(Protocol):
    async def generate_json(self, system: str, user: str) -> dict[str, object]: ...


class _RewriteItem(BaseModel):
    query: str = Field(min_length=1, max_length=4000)
    language: str


class _RewriteResponse(BaseModel):
    variants: list[_RewriteItem] = Field(min_length=1, max_length=4)


class QueryRewriter:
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
                variants = self._merge_required(query, protected, generated, max_variants)
        return variants

    async def _llm_rewrite(
        self, query: str, protected: list[str], max_variants: int
    ) -> list[QueryVariant]:
        assert self.llm is not None
        system = (
            "You rewrite cloud-native troubleshooting searches. Return JSON only. "
            "Never translate or alter protected technical terms. For a Chinese input include one "
            "Chinese query and one English official-document query. Do not answer the question."
        )
        user = (
            f"Query: {query}\nProtected terms: {protected}\n"
            f"Return at most {max_variants} variants as "
            '{"variants":[{"query":"...","language":"zh-CN|en|mixed"}]}.'
        )
        try:
            payload = await self.llm.generate_json(system, user)
            parsed = _RewriteResponse.model_validate(payload)
        except (Exception, ValidationError):
            return []
        result: list[QueryVariant] = []
        for item in parsed.variants[:max_variants]:
            language = item.language if item.language in {"zh-CN", "en", "mixed"} else "mixed"
            if not self.guard.assert_preserved(query, item.query):
                continue
            result.append(
                QueryVariant(
                    id=stable_id("qv", item.query, language, length=16),
                    query=item.query,
                    language=language,  # type: ignore[arg-type]
                    kind="bilingual",
                    protected_terms=protected,
                )
            )
        return result

    def fallback(self, query: str, max_variants: int = 3) -> list[QueryVariant]:
        protected = self.guard.extract(query)
        is_zh = contains_cjk(query)
        result = [self._variant(query, "zh-CN" if is_zh else "en", "original", protected)]
        aliases = self.guard.alias_terms(query)
        exact = protected + aliases
        if is_zh:
            english_terms = " ".join(dict.fromkeys(exact))
            english_query = (
                f"Kubernetes troubleshooting official documentation {english_terms}"
            ).strip()
            result.append(self._variant(english_query, "en", "official_terms", protected))
            if aliases:
                result.append(
                    self._variant(
                        f"{query} {' '.join(aliases)}", "mixed", "bilingual", protected
                    )
                )
        elif aliases:
            result.append(
                self._variant(f"{query} {' '.join(aliases)}", "mixed", "bilingual", protected)
            )
        return result[:max_variants]

    def _merge_required(
        self,
        query: str,
        protected: list[str],
        generated: list[QueryVariant],
        max_variants: int,
    ) -> list[QueryVariant]:
        fallback = self.fallback(query, max_variants)
        merged = generated + fallback
        if contains_cjk(query):
            zh = next((item for item in merged if item.language == "zh-CN"), fallback[0])
            en = next((item for item in merged if item.language == "en"), fallback[1])
            ordered = [zh, en] + [item for item in merged if item is not zh and item is not en]
        else:
            ordered = merged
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
        query: str, language: str, kind: str, protected: list[str]
    ) -> QueryVariant:
        return QueryVariant(
            id=stable_id("qv", query, language, length=16),
            query=query,
            language=language,  # type: ignore[arg-type]
            kind=kind,  # type: ignore[arg-type]
            protected_terms=protected,
        )
