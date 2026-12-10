from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from rag.chunking import (
    ArticleChunk,
    KnowledgeArticle,
    chunk_article,
    load_article_files,
)
from rag.vector_store import VectorStoreService


@dataclass(frozen=True)
class KnowledgeCorpus:
    articles: list[KnowledgeArticle]
    chunks: list[ArticleChunk]


def load_knowledge_corpus(
    directory: str | Path | None = None,
) -> KnowledgeCorpus:
    articles = load_article_files(directory)
    chunks = [
        chunk
        for article in articles
        for chunk in chunk_article(article)
    ]
    return KnowledgeCorpus(articles=articles, chunks=chunks)


async def reindex_vector_store(
    vector_store: VectorStoreService,
    chunks: Sequence[ArticleChunk],
) -> int:
    await vector_store.recreate()
    await vector_store.add_documents(chunks)
    return len(chunks)
