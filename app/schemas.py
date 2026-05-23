from datetime import datetime
from pydantic import BaseModel, Field

# -- User --

class UserProfile(BaseModel):
    username: str
    name: str | None
    bio: str | None
    avatar_url: str
    public_repos: int
    followers: int
    following: int
    created_at: datetime
    profile_url: str

# -- Streak --

class StreakStats(BaseModel):
    username: str
    current_streak: int = Field(description="Consecutive days with at least one commit up to today")
    longest_streak: int = Field(description="All time longest streak")
    streak_start : datetime | None
    today_committed: bool
    total_commits_last_year: int
    heatmap: dict[str,int] = Field(description="date (YYYY-MM-DD) -> commit count")

# -- language --

class LanguageEntry(BaseModel):
    name: str
    bytes: int
    percentage: float

class LanguageBreakdown(BaseModel):
    username: str
    languages: list[LanguageEntry]
    total_bytes: int
    repos_analyzed: int

# -- repo health --

class HealthBreakdown(BaseModel):
    activity: float = Field(description="Commits in last 90 days score (0-25)")
    maintenance: float = Field(description="Issue close time score (0-20")
    documentation : float = Field(description="README?LICENSE/CONTRIBUTING score (0-15)")
    community: float = Field(description="Stars/forks/watchers score (0-15)")
    ci_cd: float = Field(description="GitHub Actions presence score (0-15)")
    responsiveness: float = Field(description="PR merge time score (0-10)")

class RepoHealth(BaseModel):
    owner: str
    repo: str
    score: float = Field(ge=0, le=100)
    grade: str = Field(description="A/B/C/D grade")
    breakdown: HealthBreakdown
    scored_at: datetime

# -- Repo Languages --

class RepoLanguages(BaseModel):
    owner: str
    repo: str
    languages: list[LanguageEntry]
    total_bytes: int

# -- Summary --

class UserSummary(BaseModel):
    profile: UserProfile
    streak: StreakStats
    languages: LanguageBreakdown

# -- Compare --

class CompareUsersRequest(BaseModel):
    user_a: str
    user_b: str


class CompareUsersResponse(BaseModel):
    user_a: UserSummary
    user_b: UserSummary

# -- HealthCheck --

class RateLimitStatus(BaseModel):
    limit: int
    remaining: int
    reset_at: datetime


class RedisInfo(BaseModel):
    connected: bool
    version: str | None = None
    used_memory_human: str | None = None
    total_commands_processed: int | None = None
    keyspace_hits: int | None = None
    keyspace_misses: int | None = None
    error: str | None = None


class AppHealth(BaseModel):
    status: str
    environment: str
    github_rate_limit: RateLimitStatus | None = None
    redis: RedisInfo | None = None




