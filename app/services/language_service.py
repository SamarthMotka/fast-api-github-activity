import logging
import asyncio

from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.schemas import LanguageBreakdown, LanguageEntry
from app.services.cache_service import cache_service
from app.services.github_client import github_client

logger = logging.getLogger(__name__)


class LanguageService:
    async def get_user_languages(self, db: AsyncSession, username :str ) -> LanguageBreakdown:
        cache_key = f"language:{username}"
        cached = await cache_service.get(db, cache_key)
        if cached:
            return LanguageBreakdown(** cached)

        repos = await github_client.get_repos(username)
        # Fetch language data for all repos concurrently (max 10 at a time)
        semaphore = asyncio.Semaphore(10)

        async def fetch_one(repo: dict) -> dict:
            async with semaphore:
                try:
                    return await github_client.get_repo_languages(
                        repo["owner"]["login"], repo["name"]
                    )
                except Exception:
                    return {}

        results = await asyncio.gather(*[fetch_one(r) for r in repos])

        # Aggregate bytes per language
        totals: dict[str, int] = {}
        for lang_map in results:
            for lang, byte_count in lang_map.items():
                totals[lang] = totals.get(lang, 0) + byte_count

        total_bytes = sum(totals.values())
        entries = []
        if total_bytes > 0:
            entries = [
                LanguageEntry(
                    name=lang,
                    bytes=count,
                    percentage=round(count / total_bytes * 100, 2),
                )
                for lang, count in sorted(totals.items(), key=lambda x: x[1], reverse=True)
            ]

        breakdown = LanguageBreakdown(
            username=username,
            languages=entries,
            total_bytes=total_bytes,
            repos_analyzed=len(repos),
        )

        await cache_service.set(
            db, cache_key, breakdown.model_dump(mode="json"), settings.CACHE_TTL_LANGUAGES
        )
        return breakdown

    async def get_repo_languages(self, db: AsyncSession, owner: str, repo: str):
        from app.schemas import RepoLanguages

        cache_key = f"languages:repo:{owner}:{repo}"
        cached = await cache_service.get(db, cache_key)
        if cached:
            return cached

        raw = await github_client.get_repo_languages(owner, repo)
        total_bytes = sum(raw.values())
        entries = [
            LanguageEntry(
                name=lang,
                bytes=count,
                percentage=round(count / total_bytes * 100, 2) if total_bytes else 0,
            )
            for lang, count in sorted(raw.items(), key=lambda x: x[1], reverse=True)
        ]
        result = RepoLanguages(owner=owner, repo=repo, languages=entries, total_bytes=total_bytes)
        await cache_service.set(
            db, cache_key, result.model_dump(mode="json"), settings.CACHE_TTL_LANGUAGES
        )
        return result


language_service = LanguageService()