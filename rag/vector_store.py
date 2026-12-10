import asyncio
import hashlib
import math
import re
from collections.abc import Sequence
from typing import Any, Protocol, TypedDict

from app.core.config import Settings, get_settings
from langchain_core.embeddings import Embeddings
from qdrant_client import AsyncQdrantClient, models

from rag.chunking import ArticleChunk

WORD_PATTERN = re.compile(r"\w+", re.UNICODE)


class VectorSearchResult(TypedDict):
    id: str
    content: str
    metadata: dict[str, Any]
    score: float


class VectorStoreService(Protocol):
    async def add_documents(self, documents: Sequence[ArticleChunk]) -> None: ...

    async def recreate(self) -> None: ...

    async def search(
        self,
        query: str,
        *,
        limit: int = 5,
        category: str | None = None,
    ) -> list[VectorSearchResult]: ...

    async def delete(self, document_ids: Sequence[str]) -> None: ...

    async def count(self) -> int: ...

    async def health(self) -> bool: ...

    async def aclose(self) -> None: ...


class FakeEmbeddings(Embeddings):
    def __init__(self, dimensions: int = 384) -> None:
        if dimensions <= 0:
            raise ValueError("dimensions must be greater than zero")
        self.dimensions = dimensions

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._embed(text) for text in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._embed(text)

    def _embed(self, text: str) -> list[float]:
        vector = [0.0] * self.dimensions
        for token in WORD_PATTERN.findall(text.casefold()):
            digest = hashlib.blake2b(token.encode("utf-8"), digest_size=8).digest()
            index = int.from_bytes(digest[:4], "big") % self.dimensions
            vector[index] += 1.0 if digest[4] & 1 else -1.0

        magnitude = math.sqrt(sum(value * value for value in vector))
        if magnitude:
            vector = [value / magnitude for value in vector]
        return vector


class InMemoryVectorStore:
    def __init__(self, embeddings: Embeddings | None = None) -> None:
        self._embeddings = (
            embeddings if embeddings is not None else FakeEmbeddings()
        )
        self._documents: dict[str, tuple[ArticleChunk, list[float]]] = {}
        self._dimensions = getattr(self._embeddings, "dimensions", 384)

    async def add_documents(self, documents: Sequence[ArticleChunk]) -> None:
        if not documents:
            return
        vectors = await self._embed_documents(documents)
        for document, vector in zip(documents, vectors, strict=True):
            self._documents[document["id"]] = (document, vector)

    async def search(
        self,
        query: str,
        *,
        limit: int = 5,
        category: str | None = None,
    ) -> list[VectorSearchResult]:
        if limit <= 0:
            raise ValueError("limit must be greater than zero")
        query_vector = _validate_vector(
            await self._embeddings.aembed_query(query),
            dimensions=self._dimensions,
        )
        matches = (
            (document, vector, _cosine_similarity(query_vector, vector))
            for document, vector in self._documents.values()
            if category is None or document["category"] == category
        )
        ranked = sorted(
            matches,
            key=lambda match: (-match[2], match[0]["id"]),
        )
        return [
            _search_result(document, score)
            for document, _, score in ranked[:limit]
        ]

    async def delete(self, document_ids: Sequence[str]) -> None:
        for document_id in document_ids:
            self._documents.pop(document_id, None)

    async def recreate(self) -> None:
        self._documents.clear()

    async def count(self) -> int:
        return len(self._documents)

    async def health(self) -> bool:
        return True

    async def aclose(self) -> None:
        return None

    async def _embed_documents(
        self,
        documents: Sequence[ArticleChunk],
    ) -> list[list[float]]:
        vectors = await self._embeddings.aembed_documents(
            [document["content"] for document in documents]
        )
        if len(vectors) != len(documents):
            raise ValueError("Embedding provider returned an unexpected vector count")
        return [
            _validate_vector(vector, dimensions=self._dimensions)
            for vector in vectors
        ]


class QdrantVectorStore:
    def __init__(
        self,
        *,
        url: str,
        collection_name: str,
        dimensions: int,
        api_key: str | None = None,
        embeddings: Embeddings | None = None,
        client: AsyncQdrantClient | None = None,
    ) -> None:
        if not url.strip():
            raise ValueError("Qdrant URL must not be empty")
        if not collection_name.strip():
            raise ValueError("Qdrant collection name must not be empty")
        if dimensions <= 0:
            raise ValueError("dimensions must be greater than zero")
        self._client = (
            client
            if client is not None
            else AsyncQdrantClient(url=url, api_key=api_key)
        )
        self._collection_name = collection_name
        self._embeddings = (
            embeddings if embeddings is not None else FakeEmbeddings(dimensions)
        )
        self._dimensions = dimensions
        self._collection_lock = asyncio.Lock()
        self._collection_ready = False

    async def add_documents(self, documents: Sequence[ArticleChunk]) -> None:
        if not documents:
            return
        vectors = await self._embed_documents(documents)
        await self._ensure_collection()
        points = [
            models.PointStruct(
                id=document["id"],
                vector=vector,
                payload=_document_payload(document),
            )
            for document, vector in zip(documents, vectors, strict=True)
        ]
        await self._client.upsert(
            collection_name=self._collection_name,
            points=points,
            wait=True,
        )

    async def search(
        self,
        query: str,
        *,
        limit: int = 5,
        category: str | None = None,
    ) -> list[VectorSearchResult]:
        if limit <= 0:
            raise ValueError("limit must be greater than zero")
        await self._ensure_collection()
        query_vector = _validate_vector(
            await self._embeddings.aembed_query(query),
            dimensions=self._dimensions,
        )
        query_filter = (
            models.Filter(
                must=[
                    models.FieldCondition(
                        key="category",
                        match=models.MatchValue(value=category),
                    )
                ]
            )
            if category is not None
            else None
        )
        response = await self._client.query_points(
            collection_name=self._collection_name,
            query=query_vector,
            query_filter=query_filter,
            limit=limit,
            with_payload=True,
        )
        return [
            _qdrant_search_result(point)
            for point in response.points
        ]

    async def delete(self, document_ids: Sequence[str]) -> None:
        if not document_ids:
            return
        await self._ensure_collection()
        await self._client.delete(
            collection_name=self._collection_name,
            points_selector=models.PointIdsList(points=list(document_ids)),
            wait=True,
        )

    async def recreate(self) -> None:
        async with self._collection_lock:
            self._collection_ready = False
            if await self._client.collection_exists(self._collection_name):
                await self._client.delete_collection(self._collection_name)
            await self._create_collection()
            self._collection_ready = True

    async def count(self) -> int:
        await self._ensure_collection()
        result = await self._client.count(
            collection_name=self._collection_name,
            exact=True,
        )
        return result.count

    async def health(self) -> bool:
        await self._client.get_collections()
        return True

    async def aclose(self) -> None:
        self._collection_ready = False
        await self._client.close()

    async def _ensure_collection(self) -> None:
        if self._collection_ready:
            return
        async with self._collection_lock:
            if self._collection_ready:
                return
            if not await self._client.collection_exists(self._collection_name):
                await self._create_collection()
            self._collection_ready = True

    async def _create_collection(self) -> None:
        await self._client.create_collection(
            collection_name=self._collection_name,
            vectors_config=models.VectorParams(
                size=self._dimensions,
                distance=models.Distance.COSINE,
            ),
        )

    async def _embed_documents(
        self,
        documents: Sequence[ArticleChunk],
    ) -> list[list[float]]:
        vectors = await self._embeddings.aembed_documents(
            [document["content"] for document in documents]
        )
        if len(vectors) != len(documents):
            raise ValueError("Embedding provider returned an unexpected vector count")
        return [
            _validate_vector(vector, dimensions=self._dimensions)
            for vector in vectors
        ]


def create_vector_store(settings: Settings | None = None) -> VectorStoreService:
    config = get_settings() if settings is None else settings
    if config.embedding_provider.casefold() != "fake":
        raise ValueError(
            f"Unsupported embedding provider: {config.embedding_provider}"
        )
    embeddings = FakeEmbeddings(config.embedding_dimensions)

    if config.vector_store.casefold() == "memory":
        return InMemoryVectorStore(embeddings)
    if config.vector_store.casefold() == "qdrant":
        if not config.qdrant_url:
            raise ValueError("QDRANT_URL is required when VECTOR_STORE=qdrant")
        api_key_value = (
            config.qdrant_api_key.get_secret_value().strip()
            if config.qdrant_api_key is not None
            else ""
        )
        api_key = api_key_value or None
        return QdrantVectorStore(
            url=config.qdrant_url,
            api_key=api_key,
            collection_name=config.qdrant_collection,
            dimensions=config.embedding_dimensions,
            embeddings=embeddings,
        )
    raise ValueError(f"Unsupported vector store: {config.vector_store}")


def _validate_vector(vector: Sequence[float], *, dimensions: int) -> list[float]:
    if len(vector) != dimensions:
        raise ValueError(
            f"Embedding dimension mismatch: expected {dimensions}, got {len(vector)}"
        )
    values = [float(value) for value in vector]
    if not all(math.isfinite(value) for value in values):
        raise ValueError("Embedding vector values must be finite")
    return values


def _cosine_similarity(first: Sequence[float], second: Sequence[float]) -> float:
    return sum(left * right for left, right in zip(first, second, strict=True))


def _document_payload(document: ArticleChunk) -> dict[str, Any]:
    return {
        key: value
        for key, value in document.items()
        if key not in {"id", "content"}
    } | {"content": document["content"]}


def _search_result(
    document: ArticleChunk,
    score: float,
) -> VectorSearchResult:
    return {
        "id": document["id"],
        "content": document["content"],
        "metadata": {
            key: value
            for key, value in document.items()
            if key not in {"id", "content"}
        },
        "score": score,
    }


def _qdrant_search_result(point: models.ScoredPoint) -> VectorSearchResult:
    payload = point.payload
    if payload is None or not isinstance(payload.get("content"), str):
        raise ValueError("Qdrant returned a point without string content")
    metadata = {
        key: value
        for key, value in payload.items()
        if key != "content"
    }
    return {
        "id": str(point.id),
        "content": payload["content"],
        "metadata": metadata,
        "score": float(point.score),
    }
