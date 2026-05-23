from datetime import datetime, timezone
import logging

from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.schemas import RepoHealth, HealthBreakdown
from app.services.cache_service import cache_service
from app.services.github_client import github_client

logger = logging.getLogger(__name__)

class HealthScorer:

    """
    Score a repo 0-100 across 6 dimensions:
      Activity       25pts  — commits in last 90 days
      Maintenance    20pts  — avg issue close time
      Documentation  15pts  — README / LICENSE / CONTRIBUTING
      Community      15pts  — stars + forks + watchers
      CI/CD          15pts  — GitHub Actions workflows present
      Responsiveness 10pts  — PR merge time
    """

    async def score(self, db: AsyncSession, owner: str, repo: str) -> RepoHealth:
        cache_key = f"health:{owner}:{repo}"
        cached = await cache_service.get(db, cache_key)
        if cached:
            return RepoHealth(**cached)

        repo_data = await github_client.get_repo(owner, repo)

        activity = await self._score_activity(owner, repo)
        maintenance = await self._score_maintenance(owner, repo)
        documentation = await self._score_documentation(owner, repo, repo_data)
        community = self._score_community(repo_data)
        ci_cd = await self._score_cicd(owner, repo)
        responsiveness = await self._score_responsiveness(owner, repo)

        total = activity + maintenance + documentation + community + ci_cd + responsiveness
        grade = self._grade(total)

        breakdown = HealthBreakdown(
            activity=activity,
            maintenance=maintenance,
            documentation=documentation,
            community=community,
            ci_cd=ci_cd,
            responsiveness=responsiveness,
        )

        health = RepoHealth(
            owner=owner,
            repo=repo,
            score=round(total, 1),
            grade=grade,
            breakdown=breakdown,
            scored_at=datetime.now(timezone.utc),
        )

        await cache_service.set(
            db, cache_key, health.model_dump(mode="json"), settings.CACHE_TTL_HEALTH
        )
        return health


    # -- Individual scorer --

    async def _score_activity(self, owner: str, repo: str) -> float:
        """Up to 25pts based on weekly commit count in last 90 days."""
        try:
            activity = await github_client.get_commit_activity(owner, repo)
            # Last 13 weeks (~90 days)
            recent = activity[-13:] if len(activity) >= 13 else activity
            total_commits = sum(w.get("total", 0) for w in recent)
            # 50+ commits in 90 days → full score
            return min(25.0, (total_commits / 50) * 25)
        except Exception:
            return 0.0

    async def _score_maintenance(self, owner: str, repo: str) -> float:
        """Up to 20pts based on how quickly issues are closed."""
        try:
            issues = await github_client.get_issues(owner, repo, state="closed")
            if not issues:
                return 10.0  # neutral if no issues
            durations = []
            for issue in issues[:20]:
                created = issue.get("created_at")
                closed = issue.get("closed_at")
                if created and closed:
                    c = datetime.fromisoformat(created.replace("Z", "+00:00"))
                    cl = datetime.fromisoformat(closed.replace("Z", "+00:00"))
                    durations.append((cl - c).days)
            if not durations:
                return 10.0
            avg_days = sum(durations) / len(durations)
            # < 7 days avg → full; > 60 days → 0
            score = max(0, 20 - (avg_days / 60) * 20)
            return round(score, 1)
        except Exception:
            return 0.0

    async def _score_documentation(self, owner: str, repo: str, repo_data: dict) -> float:
        """Up to 15pts: README(5) + LICENSE(5) + CONTRIBUTING(5)."""
        score = 0.0
        if repo_data.get("description"):
            score += 2
        has_readme = await github_client.check_file_exists(owner, repo, "README.md")
        if has_readme:
            score += 5
        if repo_data.get("license"):
            score += 5
        has_contributing = await github_client.check_file_exists(owner, repo, "CONTRIBUTING.md")
        if has_contributing:
            score += 3
        return min(15.0, score)

    def _score_community(self, repo_data: dict) -> float:
        """Up to 15pts based on stars, forks, watchers."""
        stars = repo_data.get("stargazers_count", 0)
        forks = repo_data.get("forks_count", 0)
        watchers = repo_data.get("subscribers_count", 0)
        # Logarithmic scale: 100+ stars → full score
        import math
        star_score = min(8, math.log1p(stars) / math.log1p(100) * 8)
        fork_score = min(4, math.log1p(forks) / math.log1p(50) * 4)
        watch_score = min(3, math.log1p(watchers) / math.log1p(30) * 3)
        return round(star_score + fork_score + watch_score, 1)

    async def _score_cicd(self, owner: str, repo: str) -> float:
        """Up to 15pts: GitHub Actions workflows present."""
        try:
            workflows = await github_client.get_workflows(owner, repo)
            if workflows:
                return 15.0
            # Check for legacy CI files
            has_ci = await github_client.check_file_exists(owner, repo, ".travis.yml")
            return 8.0 if has_ci else 0.0
        except Exception:
            return 0.0

    async def _score_responsiveness(self, owner: str, repo: str) -> float:
        """Up to 10pts based on PR merge time."""
        try:
            pulls = await github_client.get_pulls(owner, repo, state="closed")
            merged = [p for p in pulls if p.get("merged_at")]
            if not merged:
                return 5.0  # neutral
            durations = []
            for pr in merged[:15]:
                created = datetime.fromisoformat(pr["created_at"].replace("Z", "+00:00"))
                merged_at = datetime.fromisoformat(pr["merged_at"].replace("Z", "+00:00"))
                durations.append((merged_at - created).days)
            avg = sum(durations) / len(durations)
            return round(max(0, 10 - (avg / 30) * 10), 1)
        except Exception:
            return 0.0

    def _grade(self, score: float) -> str:
        if score >= 90:
            return "A+"
        if score >= 80:
            return "A"
        if score >= 70:
            return "B"
        if score >= 55:
            return "C"
        return "D"

health_scorer = HealthScorer()
