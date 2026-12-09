import hashlib
import logging
import math
import time
from collections.abc import Callable

from app.core.config import get_settings
from app.core.redis import create_redis_client
from redis.asyncio import Redis
from redis.exceptions import RedisError
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

logger = logging.getLogger(__name__)

_INCREMENT_WINDOW_SCRIPT = """
local count = redis.call("INCR", KEYS[1])
if count == 1 then
    redis.call("EXPIRE", KEYS[1], ARGV[1])
end
return count
"""


class RateLimitMiddleware:
    def __init__(
        self,
        app: ASGIApp,
        *,
        redis_client: Redis | None = None,
        limit: int | None = None,
        window_seconds: int = 60,
        clock: Callable[[], float] = time.time,
    ) -> None:
        settings = get_settings()
        self.app = app
        self.redis = redis_client or create_redis_client(settings)
        self.limit = settings.rate_limit_per_minute if limit is None else limit
        self.window_seconds = window_seconds
        self.clock = clock

        if self.limit < 1:
            raise ValueError("Rate limit must be greater than zero")
        if self.window_seconds < 1:
            raise ValueError("Rate-limit window must be at least one second")

    async def __call__(
        self,
        scope: Scope,
        receive: Receive,
        send: Send,
    ) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        now = self.clock()
        window_number = math.floor(now / self.window_seconds)
        window_end = (window_number + 1) * self.window_seconds
        expires_in = max(1, math.ceil(window_end - now))
        client = scope.get("client")
        client_address = client[0] if client else "unknown"
        client_hash = hashlib.sha256(client_address.encode("utf-8")).hexdigest()
        key = f"clouddesk:rate-limit:{window_number}:{client_hash}"

        try:
            count = int(
                await self.redis.eval(
                    _INCREMENT_WINDOW_SCRIPT,
                    1,
                    key,
                    expires_in,
                )
            )
        except RedisError as exception:
            logger.error(
                "Rate-limit storage unavailable (%s)",
                type(exception).__name__,
            )
            response = JSONResponse(
                status_code=503,
                content={"detail": "Rate limiting is temporarily unavailable"},
                headers={"Retry-After": "1"},
            )
            await response(scope, receive, send)
            return

        if count > self.limit:
            response = JSONResponse(
                status_code=429,
                content={"detail": "Rate limit exceeded"},
                headers={"Retry-After": str(expires_in)},
            )
            await response(scope, receive, send)
            return

        await self.app(scope, receive, send)

    async def close(self) -> None:
        await self.redis.aclose()
