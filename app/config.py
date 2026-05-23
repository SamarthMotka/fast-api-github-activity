from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    APP_NAME: str = "github-stats-api"
    APP_ENV: str = "development"
    DEBUG: bool = True

    # PostgreSQL
    DATABASE_URL: str

    # Redis
    REDIS_HOST: str = "redis"
    REDIS_PORT: int = 6379
    REDIS_PASSWORD: str = ""
    REDIS_DB: int = 0

    # GitHub
    GITHUB_PAT: str
    GITHUB_API_BASE: str = "https://api.github.com"

    # Cache TTLs (seconds)
    CACHE_TTL_USER: int = 3600
    CACHE_TTL_LANGUAGES: int = 21600
    CACHE_TTL_COMMITS: int = 1800
    CACHE_TTL_HEALTH: int = 10800

    @property
    def redis_url(self) -> str:
        if self.REDIS_PASSWORD:
            return f"redis://:{self.REDIS_PASSWORD}@{self.REDIS_HOST}:{self.REDIS_PORT}/{self.REDIS_DB}"
        return f"redis://{self.REDIS_HOST}:{self.REDIS_PORT}/{self.REDIS_DB}"


settings = Settings()
