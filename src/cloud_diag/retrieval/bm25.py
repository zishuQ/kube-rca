from __future__ import annotations

from cloud_diag.db.connection import Database
from cloud_diag.db.models import SectionRecord
from cloud_diag.provenance.hashing import stable_id
from cloud_diag.retrieval.models import Candidate, QueryVariant
from cloud_diag.retrieval.scope import RetrievalScope
from cloud_diag.retrieval.terminology import MixedTokenizer


class BM25Retriever:
    def __init__(self, database: Database, tokenizer: MixedTokenizer) -> None:
        self.database = database
        self.tokenizer = tokenizer

    async def search(
        self,
        variant: QueryVariant,
        limit: int = 30,
        scope: RetrievalScope | None = None,
    ) -> list[Candidate]:
        tokens = self.tokenizer.tokens(variant.lexical_query or variant.query)
        if not tokens:
            return []
        # pg_search uses Tantivy query syntax. Each token is quoted so code
        # punctuation cannot change the query grammar, while OR preserves the
        # previous mixed-language recall behaviour.
        match_query = " OR ".join(f'"{token.replace(chr(34), chr(34) * 2)}"' for token in tokens)
        products = list(scope.products) if scope and scope.products else ["kubernetes"]
        versions = list(scope.product_versions) if scope and scope.product_versions else []
        version_clause = "AND sv.product_version IN :versions" if versions else ""
        params: dict[str, object] = {
            "match_query": match_query,
            "products": products,
            "limit": limit,
        }
        expanding = ["products"]
        if versions:
            params["versions"] = versions
            expanding.append("versions")
        rows = await self.database.fetch_all(
            f"""
            SELECT sec.*, sv.source_id, sv.language, sv.product_version, sv.commit_sha,
                   src.canonical_url, src.repository_url, src.product, src.source_tier,
                   src.license_id, src.license_url,
                   paradedb.score(sec.id) AS bm25_score
            FROM sections sec
            JOIN source_versions sv ON sv.id = sec.source_version_id
            JOIN sources src ON src.id = sv.source_id
            WHERE sec.search_text @@@ :match_query
              AND src.product IN :products
              {version_clause}
            ORDER BY bm25_score DESC
            LIMIT :limit
            """,
            params,
            expanding=expanding,
        )
        result: list[Candidate] = []
        for rank, row in enumerate(rows, start=1):
            section = SectionRecord.from_row(dict(row))
            result.append(
                Candidate(
                    id=stable_id("hit", "bm25", variant.id, section.id, length=24),
                    section_id=section.id,
                    text=section.content,
                    title=section.title,
                    file_source=section.file_source,
                    language=section.language,
                    source_url=section.canonical_url,
                    source_anchor=section.anchor,
                    source_tier=section.source_tier,  # type: ignore[arg-type]
                    product=section.product,
                    product_version=section.product_version,
                    commit_sha=section.commit_sha,
                    content_sha256=section.content_sha256,
                    retriever="bm25",
                    query_variant_id=variant.id,
                    rank=rank,
                    raw_score=float(row["bm25_score"]),
                    metadata={
                        "license_id": section.license_id,
                        "intent_hits": [variant.intent],
                        "intents": [variant.intent],
                        "direct_retrieval": True,
                    },
                )
            )
        return result
