import json
import unittest
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlsplit
from uuid import uuid4

import jwt
from app.core.config import get_settings
from app.core.database import create_database_engine, create_tables, get_session
from app.main import create_app
from app.middleware.audit import AuditMiddleware
from app.middleware.rate_limit import RateLimitMiddleware
from app.repositories import SupportArticleRepository
from app.services.knowledge_service import KnowledgeRuntime
from fakeredis.aioredis import FakeRedis
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from starlette.types import Message, Scope

from rag.chunking import load_article_files
from rag.ingest import load_knowledge_corpus
from rag.retriever import HybridRetriever
from rag.vector_store import InMemoryVectorStore


class KnowledgeApiTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.engine = create_database_engine("sqlite+aiosqlite:///:memory:")
        await create_tables(self.engine)
        self.session_factory: async_sessionmaker[AsyncSession] = async_sessionmaker(
            self.engine,
            expire_on_commit=False,
        )
        self.application = create_app()
        self.api = self.application.app.app.app.app
        self.rate_limiter: RateLimitMiddleware = self.application.app.app
        audit_middleware: AuditMiddleware = self.rate_limiter.app
        audit_middleware.session_factory = self.session_factory
        self.api.dependency_overrides[get_session] = self.override_session

        corpus = load_knowledge_corpus()
        self.vector_store = InMemoryVectorStore()
        await self.vector_store.add_documents(corpus.chunks)
        self.cache = FakeRedis(decode_responses=True)
        self.runtime = KnowledgeRuntime(
            vector_store=self.vector_store,
            retriever=HybridRetriever(
                corpus.chunks,
                self.vector_store,
                cache=self.cache,
            ),
        )
        self.api.state.knowledge_runtime = self.runtime
        async with self.session_factory() as session:
            await SupportArticleRepository(session).replace_all(
                load_article_files()
            )
            await session.commit()
        self.mfa_article = next(
            article
            for article in load_article_files()
            if article["slug"] == "mfa-account-recovery"
        )

    async def asyncTearDown(self) -> None:
        await self.runtime.aclose()
        await self.rate_limiter.close()
        await self.engine.dispose()

    async def override_session(self) -> AsyncIterator[AsyncSession]:
        async with self.session_factory() as session:
            yield session

    def _token(self, role: str = "viewer") -> str:
        now = datetime.now(UTC)
        return jwt.encode(
            {
                "sub": str(uuid4()),
                "aud": "authenticated",
                "exp": now + timedelta(hours=1),
                "app_metadata": {"role": role},
            },
            get_settings().effective_jwt_secret,
            algorithm="HS256",
        )

    async def _request(
        self,
        method: str,
        url: str,
        *,
        role: str | None = "viewer",
        body: dict[str, Any] | None = None,
    ) -> tuple[int, dict[str, Any], dict[bytes, bytes]]:
        parsed_url = urlsplit(url)
        headers = [(b"x-request-id", b"knowledge-api-test")]
        request_body = b""
        if body is not None:
            request_body = json.dumps(body).encode("utf-8")
            headers.append((b"content-type", b"application/json"))
        if role is not None:
            headers.append(
                (
                    b"authorization",
                    f"Bearer {self._token(role)}".encode("ascii"),
                )
            )
        scope: Scope = {
            "type": "http",
            "asgi": {"version": "3.0", "spec_version": "2.3"},
            "http_version": "1.1",
            "method": method,
            "scheme": "http",
            "path": parsed_url.path,
            "raw_path": parsed_url.path.encode("ascii"),
            "query_string": parsed_url.query.encode("ascii"),
            "root_path": "",
            "headers": headers,
            "client": ("127.0.0.1", 12345),
            "server": ("testserver", 80),
        }
        messages: list[Message] = []
        request_sent = False

        async def receive() -> Message:
            nonlocal request_sent
            if request_sent:
                return {"type": "http.disconnect"}
            request_sent = True
            return {
                "type": "http.request",
                "body": request_body,
                "more_body": False,
            }

        async def send(message: Message) -> None:
            messages.append(message)

        await self.application(scope, receive, send)
        response_start = next(
            message
            for message in messages
            if message["type"] == "http.response.start"
        )
        response_body = b"".join(
            message.get("body", b"")
            for message in messages
            if message["type"] == "http.response.body"
        )
        return (
            response_start["status"],
            json.loads(response_body),
            dict(response_start["headers"]),
        )

    async def test_list_detail_and_search_knowledge(self) -> None:
        status_code, response, headers = await self._request(
            "GET",
            "/api/v1/knowledge/articles?search=MFA&category=login_issue",
        )
        self.assertEqual(status_code, 200)
        self.assertIn(b"x-request-id", headers)
        self.assertEqual(len(response), 1)
        self.assertEqual(response[0]["slug"], "mfa-account-recovery")

        article_id = self.mfa_article["id"]
        status_code, detail, _ = await self._request(
            "GET",
            f"/api/v1/knowledge/articles/{article_id}",
            role="agent",
        )
        self.assertEqual(status_code, 200)
        self.assertEqual(detail["id"], article_id)
        self.assertIn("content", detail)

        status_code, result, _ = await self._request(
            "POST",
            "/api/v1/knowledge/search",
            body={
                "query": "MFA recovery",
                "top_k": 3,
                "mode": "hybrid",
                "category": "login_issue",
            },
        )
        self.assertEqual(status_code, 200)
        self.assertEqual(result["mode"], "hybrid")
        self.assertGreaterEqual(result["took_ms"], 0)
        self.assertEqual(result["results"][0]["article_id"], article_id)
        self.assertTrue(result["results"][0]["source"].startswith("kb://"))

    async def test_auth_validation_and_admin_only_reindex(self) -> None:
        async with self.session_factory() as session:
            repository = SupportArticleRepository(session)
            article = await repository.get_by_slug("mfa-account-recovery")
            if article is None:
                self.fail("MFA article was not inserted")
            article.title = "Stale title"
            await repository.create(
                id=str(uuid4()),
                slug="stale-article",
                title="Stale article",
                category="other",
                tags=[],
                summary="Stale test data.",
                content="This article should be removed during reindex.",
                source="test",
            )
            await session.commit()

        status_code, response, _ = await self._request(
            "GET",
            "/api/v1/knowledge/articles",
            role=None,
        )
        self.assertEqual(status_code, 401)
        self.assertIsInstance(response["detail"], str)

        status_code, response, _ = await self._request(
            "POST",
            "/api/v1/knowledge/reindex",
            role="agent",
        )
        self.assertEqual(status_code, 403)
        self.assertEqual(response["detail"], "Insufficient permissions")

        status_code, response, _ = await self._request(
            "POST",
            "/api/v1/knowledge/reindex",
            role="admin",
        )
        self.assertEqual(status_code, 200)
        self.assertGreater(response["indexed"], 0)
        self.assertEqual(await self.vector_store.count(), response["indexed"])
        async with self.session_factory() as session:
            repository = SupportArticleRepository(session)
            self.assertEqual(await repository.count(), 15)
            article = await repository.get_by_slug("mfa-account-recovery")
            if article is None:
                self.fail("MFA article disappeared during reindex")
            self.assertEqual(article.title, self.mfa_article["title"])
            self.assertIsNone(await repository.get_by_slug("stale-article"))

        status_code, response, _ = await self._request(
            "POST",
            "/api/v1/knowledge/search",
            body={"query": "   "},
        )
        self.assertEqual(status_code, 422)
        self.assertIsInstance(response["detail"], str)

        status_code, response, _ = await self._request(
            "GET",
            f"/api/v1/knowledge/articles/{uuid4()}",
        )
        self.assertEqual(status_code, 404)
        self.assertEqual(response["detail"], "Knowledge article not found")
