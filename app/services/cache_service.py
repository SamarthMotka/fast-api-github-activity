import json
import logging
from datetime import datetime, timezone, timedelta
from typing import Any


from app.models import CacheEntry
from sqlalchemy import select,delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.redis import get_redis

logger = logging.getLogger(__name__)

class CacheService:

    #--read--
    async def get(self, db:AsyncSession, key:str)-> dict | list | None:

        # 1.Try Redis first
        value = await self._redis_get(key)
        if value is not None:
            logger.debug("Cache L1 HIT (reids): ")
            return value

        # 2.Fallback to Postgres
        value = await self._pg_get(db,key)
        if value is not None:
            logger.debug("Cache L2 HIT (Postgres): %s — backfilling Redis", key)
            await self._redis_set_raw(key,value, ttl_seconds = 300)
            return value

        logger.debug("Cache Miss (both Layers : %s",key)
        return None


    # -- write --
    async def set(self,db:AsyncSession, key:str, value:dict | list, ttl_seconds: int) -> None:
        await self._redis_set_raw(key,value, ttl_seconds)
        await self._pg_set(db,key,value, ttl_seconds)
        logger.debug("Cache SET (both layers): %s (ttl=%ds)", key, ttl_seconds)


    # --delete --

    async def delete(self,db:AsyncSession, key:str) -> int:
        await self._redis_delete(key)
        result = await db.execute(delete(CacheEntry).where(CacheEntry.key == key))
        return result.rowcount

    async def delete_prefix(self, db: AsyncSession, prefix: str) -> int:
        redis_count = await self._redis_delete_prefix(prefix)
        result = await db.execute(
            delete(CacheEntry).where(CacheEntry.key.like(f"{prefix}%"))
        )
        pg_count = result.rowcount
        logger.info(
            "Invalidated %d Redis + %d Postgres entries for prefix '%s'",
            redis_count, pg_count, prefix,
        )
        return redis_count + pg_count

    async def purge_expired(self, db: AsyncSession) -> int:
        """Redis manages its own TTL; only purge stale Postgres rows."""
        now = datetime.now(timezone.utc)
        result = await db.execute(
            delete(CacheEntry).where(CacheEntry.expires_at <= now)
        )
        count = result.rowcount
        logger.info("Purged %d expired Postgres cache entries", count)
        return count

    # --redis helpers --

    async def _redis_get(self, key: str) -> Any | None:
        try:
            r = await get_redis()
            raw = await r.get(f"ghstats:{key}")
            if raw:
                return json.loads(raw)
        except Exception as e:
            logger.warning("Redis GET failed for '%s': %s", key, e)
        return None

    async def _redis_set_raw(self, key: str, value: Any, ttl_seconds: int) -> None:
        try:
            r = await get_redis()
            await r.setex(f"ghstats:{key}", ttl_seconds, json.dumps(value, default=str))
        except Exception as e:
            logger.warning("Redis SET failed for '%s': %s", key, e)

    async def _redis_delete(self, key: str) -> None:
        try:
            r = await get_redis()
            await r.delete(f"ghstats:{key}")
        except Exception as e:
            logger.warning("Redis DELETE failed for '%s': %s", key, e)

    async def _redis_delete_prefix(self, prefix: str) -> int:
        try:
            r = await get_redis()
            keys = await r.keys(f"ghstats:{prefix}*")
            if keys:
                await r.delete(*keys)
            return len(keys)
        except Exception as e:
            logger.warning("Redis DELETE prefix failed for '%s': %s", prefix, e)
            return 0

    async def redis_info(self) -> dict:
        """Return Redis stats for the /health endpoint."""
        try:
            r = await get_redis()
            info = await r.info("server")
            mem = await r.info("memory")
            stats = await r.info("stats")
            return {
                "connected": True,
                "version": info.get("redis_version"),
                "used_memory_human": mem.get("used_memory_human"),
                "total_commands_processed": stats.get("total_commands_processed"),
                "keyspace_hits": stats.get("keyspace_hits"),
                "keyspace_misses": stats.get("keyspace_misses"),
            }
        except Exception as e:
            return {"connected": False, "error": str(e)}

    # ── Postgres helpers ──────────────────────────────────────────────────────

    async def _pg_get(self, db: AsyncSession, key: str) -> Any | None:
        now = datetime.now(timezone.utc)
        result = await db.execute(
            select(CacheEntry).where(
                CacheEntry.key == key,
                CacheEntry.expires_at > now,
            )
        )
        entry = result.scalar_one_or_none()
        return entry.value if entry else None

    async def _pg_set(self, db: AsyncSession, key: str, value: Any, ttl_seconds: int) -> None:
        expires_at = datetime.now(timezone.utc) + timedelta(seconds=ttl_seconds)
        result = await db.execute(select(CacheEntry).where(CacheEntry.key == key))
        entry = result.scalar_one_or_none()
        if entry:
            entry.value = value
            entry.expires_at = expires_at
        else:
            db.add(CacheEntry(key=key, value=value, expires_at=expires_at))
        await db.flush()


cache_service = CacheService()






