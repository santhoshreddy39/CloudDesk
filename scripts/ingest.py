import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "backend"))

from app.core.config import get_settings
from app.core.database import (
    AsyncSessionFactory,
    create_tables,
    dispose_engine,
    engine,
)
from app.services.knowledge_service import KnowledgeRuntime, KnowledgeService

from rag.vector_store import create_vector_store


async def ingest() -> tuple[int, int, int]:
    settings = get_settings()
    runtime = KnowledgeRuntime(
        vector_store=create_vector_store(settings),
        retriever=None,
    )
    try:
        if engine.dialect.name == "sqlite":
            await create_tables()
        async with AsyncSessionFactory() as session:
            result = await KnowledgeService(
                session,
                runtime,
                settings=settings,
            ).reindex()
        return result.articles, result.chunks, result.indexed
    finally:
        try:
            await runtime.aclose()
        finally:
            await dispose_engine()


def main() -> None:
    articles, chunks, indexed = asyncio.run(ingest())
    print(
        f"Loaded {articles} articles, created {chunks} chunks, "
        f"and indexed {indexed} chunks."
    )


if __name__ == "__main__":
    main()
