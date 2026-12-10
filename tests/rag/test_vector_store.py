import unittest
from unittest.mock import AsyncMock, patch

from app.core.config import Settings
from qdrant_client import models
from qdrant_client.http.models import CountResult, QueryResponse, ScoredPoint

from rag.vector_store import (
    FakeEmbeddings,
    InMemoryVectorStore,
    QdrantVectorStore,
    create_vector_store,
)


def _article_chunk(
    document_id: str,
    content: str,
    category: str = "account",
) -> dict[str, object]:
    return {
        "id": document_id,
        "article_id": "article-id",
        "slug": "account-help",
        "title": "Account help",
        "category": category,
        "tags": ["account"],
        "summary": "Account support.",
        "heading": "Sign in",
        "content": content,
        "source": "sample_data/knowledge_base/account-help.md",
    }


class FakeEmbeddingsTests(unittest.TestCase):
    def test_generates_normalized_deterministic_vectors_at_configured_size(self) -> None:
        embeddings = FakeEmbeddings(dimensions=64)

        vector = embeddings.embed_query("MFA account recovery")

        self.assertEqual(len(vector), 64)
        self.assertAlmostEqual(sum(value * value for value in vector), 1.0)
        self.assertEqual(vector, embeddings.embed_query("MFA account recovery"))
        self.assertEqual(
            embeddings.embed_documents(["MFA account recovery"])[0],
            vector,
        )

    def test_rejects_non_positive_dimensions(self) -> None:
        with self.assertRaisesRegex(ValueError, "dimensions"):
            FakeEmbeddings(dimensions=0)


class InMemoryVectorStoreTests(unittest.IsolatedAsyncioTestCase):
    async def test_adds_searches_filters_deletes_and_counts_documents(self) -> None:
        store = InMemoryVectorStore(FakeEmbeddings(dimensions=64))
        await store.add_documents(
            [
                _article_chunk("mfa-id", "MFA recovery and account access"),
                _article_chunk("billing-id", "Billing invoice and payment", "billing"),
            ]
        )

        results = await store.search("MFA recovery", limit=2)

        self.assertEqual(await store.count(), 2)
        self.assertTrue(await store.health())
        self.assertEqual(results[0]["id"], "mfa-id")
        self.assertEqual(results[0]["metadata"]["article_id"], "article-id")
        self.assertEqual(
            [result["id"] for result in await store.search("payment", category="billing")],
            ["billing-id"],
        )

        await store.delete(["mfa-id", "missing-id"])

        self.assertEqual(await store.count(), 1)
        self.assertNotIn(
            "mfa-id",
            [result["id"] for result in await store.search("MFA recovery")],
        )

    async def test_upserts_existing_ids_and_rejects_invalid_limit(self) -> None:
        store = InMemoryVectorStore()
        await store.add_documents([_article_chunk("same-id", "Old article text")])
        await store.add_documents([_article_chunk("same-id", "Updated article text")])

        self.assertEqual(await store.count(), 1)
        self.assertEqual(
            (await store.search("Updated article text"))[0]["content"],
            "Updated article text",
        )
        with self.assertRaisesRegex(ValueError, "limit"):
            await store.search("query", limit=0)

    async def test_recreate_clears_all_indexed_documents(self) -> None:
        store = InMemoryVectorStore()
        await store.add_documents([_article_chunk("article-id", "Article content")])

        await store.recreate()

        self.assertEqual(await store.count(), 0)


class QdrantVectorStoreTests(unittest.IsolatedAsyncioTestCase):
    async def test_upserts_queries_with_category_filter_and_deletes_points(self) -> None:
        client = AsyncMock()
        client.collection_exists.return_value = False
        client.query_points.return_value = QueryResponse(
            points=[
                ScoredPoint(
                    id="mfa-id",
                    version=1,
                    score=0.9,
                    payload={
                        "content": "MFA recovery",
                        "article_id": "article-id",
                        "category": "account",
                    },
                )
            ]
        )
        store = QdrantVectorStore(
            url="http://localhost:6333",
            collection_name="knowledge",
            dimensions=64,
            embeddings=FakeEmbeddings(dimensions=64),
            client=client,
        )

        await store.add_documents([_article_chunk("mfa-id", "MFA recovery")])
        results = await store.search("MFA recovery", category="account")
        await store.delete(["mfa-id"])

        client.create_collection.assert_awaited_once()
        vectors_config = client.create_collection.await_args.kwargs["vectors_config"]
        self.assertEqual(vectors_config.size, 64)
        self.assertEqual(vectors_config.distance, models.Distance.COSINE)
        client.upsert.assert_awaited_once()
        client.query_points.assert_awaited_once()
        query_filter = client.query_points.await_args.kwargs["query_filter"]
        self.assertEqual(
            query_filter.must[0].key,
            "category",
        )
        self.assertEqual(results[0]["id"], "mfa-id")
        self.assertEqual(results[0]["score"], 0.9)
        client.delete.assert_awaited_once()

    async def test_counts_points_and_checks_qdrant_health(self) -> None:
        client = AsyncMock()
        client.collection_exists.return_value = True
        client.count.return_value = CountResult(count=4)
        store = QdrantVectorStore(
            url="http://localhost:6333",
            collection_name="knowledge",
            dimensions=64,
            client=client,
        )

        self.assertEqual(await store.count(), 4)
        self.assertTrue(await store.health())
        client.get_collections.assert_awaited_once()

    async def test_recreate_replaces_collection(self) -> None:
        client = AsyncMock()
        client.collection_exists.return_value = True
        store = QdrantVectorStore(
            url="http://localhost:6333",
            collection_name="knowledge",
            dimensions=64,
            client=client,
        )

        await store.recreate()

        client.delete_collection.assert_awaited_once_with("knowledge")
        client.create_collection.assert_awaited_once()

    def test_factory_chooses_configured_store_and_fails_for_missing_qdrant_url(self) -> None:
        memory_store = create_vector_store(
            Settings(_env_file=None, vector_store="memory", embedding_dimensions=64)
        )
        with patch("rag.vector_store.AsyncQdrantClient") as client_factory:
            qdrant_store = create_vector_store(
                Settings(
                    _env_file=None,
                    vector_store="qdrant",
                    qdrant_url="http://localhost:6333",
                    embedding_dimensions=64,
                )
            )

        self.assertIsInstance(memory_store, InMemoryVectorStore)
        self.assertIsInstance(qdrant_store, QdrantVectorStore)
        client_factory.assert_called_once_with(
            url="http://localhost:6333",
            api_key=None,
        )
        with self.assertRaisesRegex(ValueError, "QDRANT_URL"):
            create_vector_store(
                Settings(_env_file=None, vector_store="qdrant", qdrant_url=None)
            )
