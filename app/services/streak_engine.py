import logging
from collections import defaultdict
from datetime import date, datetime,timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.schemas import StreakStats
from app.services.cache_service import cache_service
from app.services.github_client import github_client

logger = logging.getLogger(__name__)

class StreakEngine:
    async def get_streak(self, db: AsyncSession, username: str) -> StreakStats:
        cache_key = f"streak:{username}"
        cached = await cache_service.get(db, cache_key)
        if cached:
            return StreakStats(**cached)

        events = await github_client.get_user_events(username)
        heatmap = self._build_heatmap(events)
        streak_data = self._calculate_streak(heatmap)
        total_commits = sum(heatmap.values())

        stats = StreakStats(
            username=username,
            current_streak=streak_data["current"],
            longest_streak=streak_data["longest"],
            streak_start=streak_data["streak_start"],
            today_committed=streak_data["today_committed"],
            total_commits_last_year=total_commits,
            heatmap=heatmap,
        )

        await cache_service.set(db, cache_key, stats.model_dump(mode="json"), settings.CACHE_TTL_COMMITS)
        return stats

    def _build_heatmap(self, events: list[dict]) -> dict[str, int]:
        """Extract PushEvent commits and group by date."""
        heatmap: dict[str, int] = defaultdict(int)
        for event in events:
            if event.get("type") != "PushEvent":
                continue
            payload = event.get("payload", {})
            commit_count = len(payload.get("commits", []))
            if commit_count == 0:
                continue
            created_at = event.get("created_at", "")
            try:
                day = datetime.fromisoformat(created_at.replace("Z", "+00:00")).date()
                heatmap[str(day)] += commit_count
            except (ValueError, AttributeError):
                continue
        return dict(heatmap)

    def _calculate_streak(self, heatmap: dict[str, int]) -> dict:
        today = date.today()
        committed_days = {date.fromisoformat(d) for d in heatmap}

        # Current streak
        current = 0
        streak_start = None
        check = today
        if check not in committed_days:
            check = today - timedelta(days=1)  # allow yesterday as grace

        while check in committed_days:
            current += 1
            streak_start = check
            check -= timedelta(days=1)

        today_committed = today in committed_days

        # Longest streak (walk all known days)
        if not committed_days:
            return {
                "current": 0,
                "longest": 0,
                "streak_start": None,
                "today_committed": False,
            }

        sorted_days = sorted(committed_days)
        longest = 0
        run = 1
        for i in range(1, len(sorted_days)):
            if (sorted_days[i] - sorted_days[i - 1]).days == 1:
                run += 1
                longest = max(longest, run)
            else:
                run = 1
        longest = max(longest, run, current)

        return {
            "current": current,
            "longest": longest,
            "streak_start": streak_start.isoformat() if streak_start else None,
            "today_committed": today_committed,
        }

streak_engine = StreakEngine()