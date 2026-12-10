from typing import Annotated
from uuid import UUID

from app.core.database import get_session
from app.core.security import UserRole, require_role
from app.schemas.support import (
    KnowledgeArticleDetailResponse,
    KnowledgeArticleListQuery,
    KnowledgeArticleResponse,
    KnowledgeReindexResponse,
    KnowledgeSearchRequest,
    KnowledgeSearchResponse,
)
from app.services.knowledge_service import KnowledgeRuntime, KnowledgeService
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(prefix="/api/v1/knowledge", tags=["knowledge"])


def get_knowledge_runtime(request: Request) -> KnowledgeRuntime:
    runtime = getattr(request.app.state, "knowledge_runtime", None)
    if not isinstance(runtime, KnowledgeRuntime):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Knowledge service is not initialized",
        )
    return runtime


@router.get(
    "/articles",
    response_model=list[KnowledgeArticleResponse],
    dependencies=[Depends(require_role(UserRole.VIEWER))],
)
async def list_articles(
    query: Annotated[KnowledgeArticleListQuery, Depends()],
    session: Annotated[AsyncSession, Depends(get_session)],
    runtime: Annotated[KnowledgeRuntime, Depends(get_knowledge_runtime)],
) -> list[KnowledgeArticleResponse]:
    articles = await KnowledgeService(session, runtime).list_articles(query)
    return [
        KnowledgeArticleResponse.model_validate(article)
        for article in articles
    ]


@router.get(
    "/articles/{article_id}",
    response_model=KnowledgeArticleDetailResponse,
    dependencies=[Depends(require_role(UserRole.VIEWER))],
)
async def get_article(
    article_id: UUID,
    session: Annotated[AsyncSession, Depends(get_session)],
    runtime: Annotated[KnowledgeRuntime, Depends(get_knowledge_runtime)],
) -> KnowledgeArticleDetailResponse:
    article = await KnowledgeService(session, runtime).get_article(article_id)
    if article is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Knowledge article not found",
        )
    return KnowledgeArticleDetailResponse.model_validate(article)


@router.post(
    "/search",
    response_model=KnowledgeSearchResponse,
    dependencies=[Depends(require_role(UserRole.VIEWER))],
)
async def search_knowledge(
    query: KnowledgeSearchRequest,
    session: Annotated[AsyncSession, Depends(get_session)],
    runtime: Annotated[KnowledgeRuntime, Depends(get_knowledge_runtime)],
) -> KnowledgeSearchResponse:
    return await KnowledgeService(session, runtime).search(query)


@router.post(
    "/reindex",
    response_model=KnowledgeReindexResponse,
    dependencies=[Depends(require_role(UserRole.ADMIN))],
)
async def reindex_knowledge(
    session: Annotated[AsyncSession, Depends(get_session)],
    runtime: Annotated[KnowledgeRuntime, Depends(get_knowledge_runtime)],
) -> KnowledgeReindexResponse:
    result = await KnowledgeService(session, runtime).reindex()
    return KnowledgeReindexResponse(indexed=result.indexed)
