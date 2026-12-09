from app.core.config import Settings, get_settings
from redis.asyncio import Redis


def create_redis_client(settings: Settings | None = None) -> Redis:
    selected_settings = settings or get_settings()
    redis_url = selected_settings.redis_url.strip()

    if selected_settings.use_fake_redis or not redis_url:
        from fakeredis.aioredis import FakeRedis

        return FakeRedis(decode_responses=True)

    return Redis.from_url(redis_url, decode_responses=True)
