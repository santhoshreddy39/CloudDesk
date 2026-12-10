from dataclasses import dataclass
from pathlib import Path
from time import perf_counter
from uuid import UUID

from app.core.config import Settings, get_settings
from app.models.entities import SupportArticle
from app.repositories import SupportArticleRepository
from app.schemas.common import Category
from app.schemas.support import (
    KnowledgeArticleListQuery,
    KnowledgeSearchRequest,
    KnowledgeSearchResponse,
)
from sqlalchemy.ext.asyncio import AsyncSession

from rag.chunking import ArticleChunk, KnowledgeArticle
from rag.ingest import load_knowledge_corpus, reindex_vector_store
from rag.retriever import HybridRetriever
from rag.vector_store import VectorStoreService, create_vector_store

MAX_ARTICLE_LIST_SIZE = 100
REPOSITORY_ROOT = Path(__file__).resolve().parents[3]


@dataclass(frozen=True)
class KnowledgeReindexResult:
    indexed: int
    articles: int
    chunks: int


@dataclass
class KnowledgeRuntime:
    vector_store: VectorStoreService
    retriever: HybridRetriever | None

    async def aclose(self) -> None:
        try:
            if self.retriever is not None:
                await self.retriever.aclose()
        finally:
            await self.vector_store.aclose()


class KnowledgeService:
    def __init__(
        self,
        session: AsyncSession,
        runtime: KnowledgeRuntime,
        *,
        settings: Settings | None = None,
    ) -> None:
        self.articles = SupportArticleRepository(session)
        self.runtime = runtime
        self.settings = get_settings() if settings is None else settings

    async def list_articles(
        self,
        query: KnowledgeArticleListQuery,
    ) -> list[SupportArticle]:
        return await self.articles.search(
            query=query.search,
            category=query.category.value if query.category is not None else None,
            limit=MAX_ARTICLE_LIST_SIZE,
        )

    async def get_article(self, article_id: UUID) -> SupportArticle | None:
        return await self.articles.get(str(article_id))

    async def search(
        self,
        query: KnowledgeSearchRequest,
    ) -> KnowledgeSearchResponse:
        if self.runtime.retriever is None:
            raise RuntimeError("Knowledge retrieval is not initialized")
        started = perf_counter()
        results = await self.runtime.retriever.retrieve(
            query.query,
            mode=query.mode,
            category=query.category.value if query.category is not None else None,
            top_k=query.top_k,
        )
        return KnowledgeSearchResponse(
            results=results,
            mode=query.mode,
            took_ms=max(0, round((perf_counter() - started) * 1000)),
        )

    async def reindex(self) -> KnowledgeReindexResult:
        corpus = load_knowledge_corpus(_article_directory(self.settings))
        articles = _validate_article_categories(corpus.articles)
        chunks = _with_validated_categories(corpus.chunks)
        async with self.articles.session.begin():
            await self.articles.replace_all(articles)
            indexed = await reindex_vector_store(
                self.runtime.vector_store,
                chunks,
            )
            if self.runtime.retriever is not None:
                await self.runtime.retriever.replace_chunks(chunks)
        return KnowledgeReindexResult(
            indexed=indexed,
            articles=len(articles),
            chunks=len(chunks),
        )


async def create_knowledge_runtime(
    settings: Settings | None = None,
) -> KnowledgeRuntime:
    config = get_settings() if settings is None else settings
    corpus = load_knowledge_corpus(_article_directory(config))
    _validate_article_categories(corpus.articles)
    chunks = _with_validated_categories(corpus.chunks)
    vector_store = create_vector_store(config)
    runtime: KnowledgeRuntime | None = None
    try:
        if await vector_store.count() == 0:
            await vector_store.add_documents(chunks)
        runtime = KnowledgeRuntime(
            vector_store=vector_store,
            retriever=HybridRetriever(chunks, vector_store),
        )
        return runtime
    finally:
        if runtime is None:
            await vector_store.aclose()


def _article_directory(settings: Settings) -> Path:
    sample_directory = Path(settings.sample_data_dir)
    if not sample_directory.is_absolute():
        sample_directory = REPOSITORY_ROOT / sample_directory
    return sample_directory / "knowledge_base"


def _validate_article_categories(
    articles: list[KnowledgeArticle],
) -> list[KnowledgeArticle]:
    validated: list[KnowledgeArticle] = []
    for article in articles:
        try:
            category = Category(article["category"]).value
        except ValueError as error:
            raise ValueError(
                f"Article has an unknown category in {article['source']}"
            ) from error
        validated.append({**article, "category": category})
    return validated


def _with_validated_categories(
    chunks: list[ArticleChunk],
) -> list[ArticleChunk]:
    validated: list[ArticleChunk] = []
    for chunk in chunks:
        try:
            category = Category(chunk["category"]).value
        except ValueError as error:
            raise ValueError(
                f"Article has an unknown category in {chunk['source']}"
            ) from error
        validated.append({**chunk, "category": category})
    return validated
