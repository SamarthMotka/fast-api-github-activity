from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db
from app.schemas import AppHealth, RateLimitStatus, CompareUsersResponse, CompareUsersRequest, RepoLanguages, \
    RepoHealth, UserSummary, LanguageBreakdown, StreakStats, UserProfile
from app.services.language_service import language_service
from app.services.cache_service import cache_service
from app.services.github_client import github_client
from app.services.health_scorer import health_scorer
from app.services.streak_engine import streak_engine

apiRouter = APIRouter()

# -- user --

@apiRouter.get("/users/{username}", response_model=UserProfile, tags=["Users"])
async def get_user(username: str, db: AsyncSession = Depends(get_db)):
    cache_key = f"profile:{username}"
    cached = await cache_service.get(db, cache_key)
    if cached:
        return UserProfile(**cached)
    try:
        data = await github_client.get_user(username)
    except ValueError:
        raise HTTPException(status_code=404, detail=f"User '{username}' not found on GitHub")

    profile = UserProfile(
        username=data["login"],
        name=data.get("name"),
        bio=data.get("bio"),
        avatar_url=data["avatar_url"],
        public_repos=data["public_repos"],
        followers=data["followers"],
        following=data["following"],
        created_at=data["created_at"],
        profile_url=data["html_url"],
    )
    await cache_service.set(db, cache_key, profile.model_dump(mode="json"), settings.CACHE_TTL_USER)
    return profile


@apiRouter.get("/users/{username}/streak", response_model=StreakStats, tags=["Users"])
async def get_streak(username: str, db: AsyncSession = Depends(get_db)):
    return await streak_engine.get_streak(db, username)


@apiRouter.get("/users/{username}/languages", response_model=LanguageBreakdown, tags=["Users"])
async def get_user_languages(username: str, db: AsyncSession = Depends(get_db)):
    return await language_service.get_user_languages(db, username)


@apiRouter.get("/users/{username}/summary", response_model=UserSummary, tags=["Users"])
async def get_user_summary(username: str, db: AsyncSession = Depends(get_db)):
    import asyncio
    profile, streak, languages = await asyncio.gather(
        get_user(username, db),
        streak_engine.get_streak(db, username),
        language_service.get_user_languages(db, username),
    )
    return UserSummary(profile=profile, streak=streak, languages=languages)


# ── Repos ─────────────────────────────────────────────────────────────────────

@apiRouter.get("/repos/{owner}/{repo}/health", response_model=RepoHealth, tags=["Repos"])
async def get_repo_health(owner: str, repo: str, db: AsyncSession = Depends(get_db)):
    try:
        return await health_scorer.score(db, owner, repo)
    except ValueError:
        raise HTTPException(status_code=404, detail=f"Repo '{owner}/{repo}' not found")


@apiRouter.get("/repos/{owner}/{repo}/languages", response_model=RepoLanguages, tags=["Repos"])
async def get_repo_languages(owner: str, repo: str, db: AsyncSession = Depends(get_db)):
    return await language_service.get_repo_languages(db, owner, repo)


# ── Compare ───────────────────────────────────────────────────────────────────

@apiRouter.post("/compare/users", response_model=CompareUsersResponse, tags=["Compare"])
async def compare_users(body: CompareUsersRequest, db: AsyncSession = Depends(get_db)):
    import asyncio
    user_a, user_b = await asyncio.gather(
        get_user_summary(body.user_a, db),
        get_user_summary(body.user_b, db),
    )
    return CompareUsersResponse(user_a=user_a, user_b=user_b)


# ── Cache management ──────────────────────────────────────────────────────────

@apiRouter.delete("/cache/{username}", tags=["Cache"])
async def invalidate_user_cache(username: str, db: AsyncSession = Depends(get_db)):
    deleted = await cache_service.delete_prefix(db, username)
    return {
        "message": f"Invalidated all cache entries for '{username}' (Redis + Postgres)",
        "deleted": deleted,
    }


# ── Health ────────────────────────────────────────────────────────────────────

@apiRouter.get("/health", response_model=AppHealth, tags=["System"])
async def health_check(db: AsyncSession = Depends(get_db)):
    # GitHub rate limit
    rate_limit = None
    try:
        rl = await github_client.get_rate_limit()
        core = rl["resources"]["core"]
        rate_limit = RateLimitStatus(
            limit=core["limit"],
            remaining=core["remaining"],
            reset_at=datetime.fromtimestamp(core["reset"], tz=timezone.utc),
        )
    except Exception:
        pass

    # Redis stats
    redis_info = await cache_service.redis_info()

    return AppHealth(
        status="ok",
        environment=settings.APP_ENV,
        github_rate_limit=rate_limit,
        redis=redis_info,
    )
