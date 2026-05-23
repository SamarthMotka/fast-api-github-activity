import logging
from typing import Optional

import  redis.asyncio as aioredis

from app.config import settings

logger = logging.getLogger(__name__)
_redis_pool_ : Optional[aioredis.Redis] = None

async def get_redis() -> aioredis.Redis:
    """Return the shared Redis connection pool. Call once at startup."""
    global _redis_pool_
    if _redis_pool_ is None:
        _redis_pool_ = aioredis.from_url(
            settings.redis_url,
            encoding = "utf-8",
            decode_responses = True,
            socket_connect_timeout = 5,
            socket_timeout = 5,
            retry_on_timeout = True,
            health_check_interval = 60,
        )
        logger.info(f"Redis connection pool created %s", settings.redis_url)
    return _redis_pool_

async def close_redis() -> None:
    global _redis_pool_
    if _redis_pool_ is not None:
        await _redis_pool_.aclose()
        _redis_pool_ = None
        logger.info(f"Redis connection pool closed %s", settings.redis_url)

async def ping_redis() -> bool:
    try:
        r = await get_redis()
        return await r.ping()
    except Exception as e:
        logger.warn("Redis ping failed: %s",e)
        return False