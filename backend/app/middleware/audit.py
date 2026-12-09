from app.core.database import AsyncSessionFactory
from app.core.security import AuthenticatedUser
from app.repositories import AuditLogRepository, ProfileRepository
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from starlette.types import ASGIApp, Message, Receive, Scope, Send


class AuditMiddleware:
    def __init__(
        self,
        app: ASGIApp,
        *,
        session_factory: async_sessionmaker[AsyncSession] = AsyncSessionFactory,
    ) -> None:
        self.app = app
        self.session_factory = session_factory

    async def __call__(
        self,
        scope: Scope,
        receive: Receive,
        send: Send,
    ) -> None:
        if scope["type"] != "http" or scope["method"].upper() == "GET":
            await self.app(scope, receive, send)
            return

        status_code = 500

        async def send_with_status(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = message["status"]
            await send(message)

        try:
            await self.app(scope, receive, send_with_status)
        finally:
            state = scope.get("state", {})
            request_id = state.get("request_id") if isinstance(state, dict) else None
            if not isinstance(request_id, str):
                raise TypeError(
                    "AuditMiddleware requires RequestIdMiddleware outside it"
                )

            principal = (
                state.get("authenticated_user") if isinstance(state, dict) else None
            )
            actor_subject = (
                principal.subject
                if isinstance(principal, AuthenticatedUser)
                else None
            )
            async with self.session_factory() as session:
                profile = (
                    await ProfileRepository(session).get(actor_subject)
                    if actor_subject is not None
                    else None
                )
                await AuditLogRepository(session).create(
                    actor_id=profile.id if profile is not None else None,
                    method=scope["method"].upper(),
                    path=scope["path"],
                    status_code=status_code,
                    request_id=request_id,
                    details={},
                )
                await session.commit()
