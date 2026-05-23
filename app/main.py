import logging
from fastapi import FastAPI
from contextlib import asynccontextmanager

from fastapi.middleware.cors import CORSMiddleware

from app.database import engine, Base
from app.redis import get_redis, ping_redis, close_redis
from app.routers.api import apiRouter
from app.services.github_client import github_client
from app.config import settings


logging.basicConfig(
    level=logging.DEBUG if settings.DEBUG else logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)




@asynccontextmanager
async def lifespan(app: FastAPI):


    # -- Startup --
    logger.info("Starting up — creating DB tables...")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    logger.info("Postgres ready.")

    logger.info("Connecting to Redis...")
    await get_redis()
    ok = await ping_redis()
    logger.info("Redis ping: %s", "OK" if ok else "FAILED — falling back to Postgres cache only")

    yield

    # -- Shutdown --
    logger.info("Shutting down...")
    await github_client.close()
    await close_redis()

app = FastAPI(
    title="Github Stats and Activity api",
    description="Enriched GitHub stats — commit streaks, language breakdowns, repo health scores.",
    version = "1.0.0",
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(apiRouter)


@app.get("/", tags=["Root"])
async def root():
    return {
        "name": settings.APP_NAME,
        "docs": "/docs",
        "health": "/health",
    }
