import unittest
from collections.abc import Sequence
from typing import Any

from fakeredis.aioredis import FakeRedis

from rag.chunking import ArticleChunk, chunk_article, load_article_files
from rag.retriever import (
    CACHE_TTL_SECONDS,
    HybridRetriever,
    Reranker,
    _reciprocal_rank_fusion,
)
from rag.vector_store import (
    FakeEmbeddings,
    InMemoryVectorStore,
    VectorSearchResult,
)


def _chunk(
    document_id: str,
    *,
    article_id: str,
    slug: str,
    title: str,
    category: str,
    heading: str,
    content: str,
) -> ArticleChunk:
    return {
        "id": document_id,
        "article_id": article_id,
        "slug": slug,
        "title": title,
        "category": category,
        "tags": [],
        "summary": title,
        "heading": heading,
        "content": content,
        "source": f"sample_data/knowledge_base/{slug}.md",
    }


def _hit(chunk: ArticleChunk, score: float) -> VectorSearchResult:
    return {
        "id": chunk["id"],
        "content": chunk["content"],
        "metadata": {
            key: value
            for key, value in chunk.items()
            if key not in {"id", "content"}
        },
        "score": score,
    }


class StaticVectorStore:
    def __init__(self, results: Sequence[VectorSearchResult]) -> None:
        self.results = list(results)
        self.calls: list[dict[str, Any]] = []

    async def add_documents(self, documents: Sequence[ArticleChunk]) -> None:
        del documents

    async def recreate(self) -> None:
        self.results.clear()

    async def search(
        self,
        query: str,
        *,
        limit: int = 5,
        category: str | None = None,
    ) -> list[VectorSearchResult]:
        self.calls.append(
            {"query": query, "limit": limit, "category": category}
        )
        return [
            result
            for result in self.results
            if category is None or result["metadata"]["category"] == category
        ][:limit]

    async def delete(self, document_ids: Sequence[str]) -> None:
        del document_ids

    async def count(self) -> int:
        return len(self.results)

    async def health(self) -> bool:
        return True

    async def aclose(self) -> None:
        return None


class HybridRetrieverTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.cache = FakeRedis(decode_responses=True)

    async def asyncTearDown(self) -> None:
        await self.cache.aclose()

    async def test_hybrid_modes_filters_and_unique_article_evidence(self) -> None:
        mfa_first = _chunk(
            "mfa-1",
            article_id="mfa-article",
            slug="mfa-account-recovery",
            title="MFA account recovery",
            category="login_issue",
            heading="Recover access",
            content="MFA recovery steps for a lost device.",
        )
        mfa_second = _chunk(
            "mfa-2",
            article_id="mfa-article",
            slug="mfa-account-recovery",
            title="MFA account recovery",
            category="login_issue",
            heading="Protect the account",
            content="Protect an account during MFA recovery.",
        )
        billing = _chunk(
            "billing-1",
            article_id="billing-article",
            slug="billing-seat-adjustments",
            title="Billing seat adjustments",
            category="billing",
            heading="Review the invoice",
            content="Review billing seats on an invoice.",
        )
        vector_store = StaticVectorStore(
            [_hit(mfa_first, 0.9), _hit(mfa_second, 0.8), _hit(billing, 0.7)]
        )
        retriever = HybridRetriever(
            [mfa_first, mfa_second, billing],
            vector_store,
            cache=self.cache,
        )

        semantic = await retriever.retrieve(
            "MFA recovery",
            mode="semantic",
            category="login_issue",
            top_k=5,
        )
        keyword = await retriever.retrieve(
            "MFA recovery",
            mode="keyword",
            category="login_issue",
            top_k=5,
        )
        hybrid = await retriever.retrieve(
            "MFA recovery",
            mode="hybrid",
            category="login_issue",
            top_k=5,
        )

        self.assertEqual(len(semantic), 1)
        self.assertEqual(len(keyword), 1)
        self.assertEqual(len(hybrid), 1)
        for result in (semantic[0], keyword[0], hybrid[0]):
            self.assertEqual(result["article_id"], "mfa-article")
            self.assertIn(
                result["source"],
                {
                    "kb://mfa-account-recovery#recover-access",
                    "kb://mfa-account-recovery#protect-the-account",
                },
            )
            self.assertEqual(result["url"], "/knowledge/mfa-article")
        self.assertEqual(len(vector_store.calls), 2)

    async def test_reciprocal_rank_fusion_combines_both_orderings(self) -> None:
        first = _chunk(
            "first",
            article_id="article-1",
            slug="first",
            title="First",
            category="other",
            heading="Overview",
            content="First content.",
        )
        second = _chunk(
            "second",
            article_id="article-2",
            slug="second",
            title="Second",
            category="other",
            heading="Overview",
            content="Second content.",
        )

        fused = _reciprocal_rank_fusion(
            [_hit(first, 0.1), _hit(second, 0.9)],
            [_hit(second, 0.1), _hit(first, 0.9)],
        )

        self.assertEqual([result["id"] for result in fused], ["first", "second"])
        expected_score = 1 / 61 + 1 / 62
        self.assertAlmostEqual(fused[0]["score"], expected_score)
        self.assertAlmostEqual(fused[1]["score"], expected_score)

    async def test_heuristic_reranks_category_match_then_title_overlap(self) -> None:
        category_match = _chunk(
            "category-match",
            article_id="article-1",
            slug="billing-policy",
            title="Account updates",
            category="billing",
            heading="Overview",
            content="Billing account guidance.",
        )
        title_match = _chunk(
            "title-match",
            article_id="article-2",
            slug="billing-seats",
            title="Billing seats",
            category="other",
            heading="Overview",
            content="Billing information.",
        )
        unrelated = _chunk(
            "unrelated",
            article_id="article-3",
            slug="account-help",
            title="Account help",
            category="other",
            heading="Overview",
            content="General support.",
        )
        retriever = HybridRetriever(
            [category_match, title_match, unrelated],
            StaticVectorStore(
                [
                    _hit(unrelated, 0.5),
                    _hit(title_match, 0.5),
                    _hit(category_match, 0.5),
                ]
            ),
            cache=self.cache,
        )

        results = await retriever.retrieve("billing", mode="semantic", top_k=3)

        self.assertEqual(
            [result["id"] for result in results],
            ["category-match", "title-match", "unrelated"],
        )

    async def test_cache_uses_mode_category_top_k_query_and_ttl(self) -> None:
        article = _chunk(
            "mfa-1",
            article_id="mfa-article",
            slug="mfa-account-recovery",
            title="MFA account recovery",
            category="login_issue",
            heading="Recover access",
            content="MFA recovery steps.",
        )
        vector_store = StaticVectorStore([_hit(article, 0.9)])
        retriever = HybridRetriever(
            [article],
            vector_store,
            cache=self.cache,
        )

        first = await retriever.retrieve(
            "  MFA recovery  ",
            mode="semantic",
            category="login_issue",
            top_k=3,
        )
        second = await retriever.retrieve(
            "MFA recovery",
            mode="semantic",
            category="login_issue",
            top_k=3,
        )

        self.assertEqual(first, second)
        self.assertEqual(len(vector_store.calls), 1)
        ttl = await self.cache.ttl("rag:semantic:login_issue:3:MFA recovery")
        self.assertGreater(ttl, 0)
        self.assertLessEqual(ttl, CACHE_TTL_SECONDS)

    async def test_optional_reranker_orders_candidates_before_article_deduplication(self) -> None:
        first = _chunk(
            "first",
            article_id="article-1",
            slug="first",
            title="Account recovery",
            category="account",
            heading="First section",
            content="Account recovery guidance.",
        )
        second = _chunk(
            "second",
            article_id="article-1",
            slug="first",
            title="Account recovery",
            category="account",
            heading="Second section",
            content="More account recovery guidance.",
        )
        third = _chunk(
            "third",
            article_id="article-2",
            slug="second",
            title="Account security",
            category="account",
            heading="Secure the account",
            content="Account security guidance.",
        )

        class ReverseReranker(Reranker):
            async def rerank(
                self,
                query: str,
                candidates: Sequence[VectorSearchResult],
            ) -> Sequence[str]:
                del query
                return [candidate["id"] for candidate in reversed(candidates)]

        retriever = HybridRetriever(
            [first, second, third],
            StaticVectorStore([_hit(first, 0.9), _hit(second, 0.8), _hit(third, 0.7)]),
            cache=self.cache,
            reranker=ReverseReranker(),
        )

        results = await retriever.retrieve("account recovery", mode="semantic", top_k=3)

        self.assertEqual(
            [(result["id"], result["article_id"]) for result in results],
            [("third", "article-2"), ("second", "article-1")],
        )

    async def test_mfa_article_is_retrievable_from_all_fifteen_articles(self) -> None:
        chunks = [
            chunk
            for article in load_article_files()
            for chunk in chunk_article(article)
        ]
        vector_store = InMemoryVectorStore(FakeEmbeddings())
        await vector_store.add_documents(chunks)
        retriever = HybridRetriever(chunks, vector_store, cache=self.cache)

        results = await retriever.retrieve(
            "MFA recovery after losing a device",
            category="login_issue",
            top_k=3,
        )

        self.assertLessEqual(len(results), 3)
        self.assertTrue(results)
        self.assertTrue(
            any(
                result["source"].startswith("kb://mfa-account-recovery#")
                for result in results
            )
        )
        self.assertEqual(
            len({result["article_id"] for result in results}),
            len(results),
        )

    async def test_rejects_empty_query_invalid_mode_and_nonpositive_top_k(self) -> None:
        retriever = HybridRetriever([], StaticVectorStore([]), cache=self.cache)

        with self.assertRaisesRegex(ValueError, "query"):
            await retriever.retrieve(" ")
        with self.assertRaisesRegex(ValueError, "mode"):
            await retriever.retrieve("query", mode="unsupported")  # type: ignore[arg-type]
        with self.assertRaisesRegex(ValueError, "top_k"):
            await retriever.retrieve("query", top_k=0)
