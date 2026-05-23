import logging

import httpx

from app.config import settings

logger = logging.getLogger(__name__)

class GitHubClient:

    """
    Async GitHub REST API client.
    - Bearer token auth (5000 req/hr)
    - ETag support to avoid wasting rate limit quota
    - Raises on 4xx/5xx with useful messages
    """

    def __init__(self):
        self._etags: dict[str, str] = {}
        self._client = httpx.AsyncClient(
            base_url=settings.GITHUB_API_BASE,
            headers={
                "Authorization": f"Bearer {settings.GITHUB_PAT}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
                "User-Agent": "github-stats-api"
            },
            timeout=15.0,
        )

    async def _get(self, path: str, params: dict | None = None) -> dict | list | None:
        headers = {}
        if path in self._etags:
            headers["If-None-Match"] = self._etags[path]

        resp = await self._client.get(path, params=params, headers=headers)

        if resp.status_code == 304:
            logger.debug("ETag hit for %s — not modified", path)
            return None  # caller should use cached value

        if resp.status_code == 404:
            raise ValueError(f"Not found: {path}")

        if resp.status_code == 403:
            reset = resp.headers.get("X-RateLimit-Reset", "unknown")
            raise RuntimeError(f"GitHub rate limit hit. Resets at: {reset}")

        resp.raise_for_status()

        etag = resp.headers.get("ETag")
        if etag:
            self._etags[path] = etag

        return resp.json()

    # -- Public methods --

    async def get_user(self, username: str) -> dict:
        return await self._get(f"/users/{username}")

    async def get_repos(self, username: str) -> list[dict]:
        """Fetch all public repos (handles pagination)."""
        repos = []
        page = 1
        while True:
            page_data = await self._get(
                f"/users/{username}/repos",
                params={"per_page": 100, "page": page, "type": "owner"},
            )
            if not page_data:
                break
            repos.extend(page_data)
            if len(page_data) < 100:
                break
            page += 1
        return repos

    async def get_repo(self, owner: str, repo: str) -> dict:
        return await self._get(f"/repos/{owner}/{repo}")

    async def get_repo_languages(self, owner: str, repo: str) -> dict:
        return await self._get(f"/repos/{owner}/{repo}/languages") or {}

    async def get_repo_contributors(self, owner: str, repo: str) -> list[dict]:
        data = await self._get(f"/repos/{owner}/{repo}/contributors", params={"per_page": 100})
        return data or []

    async def get_user_events(self, username: str) -> list[dict]:
        """Fetch up to 300 recent public events (GitHub caps at 300)."""
        events = []
        for page in range(1, 4):
            page_data = await self._get(
                f"/users/{username}/events/public",
                params={"per_page": 100, "page": page},
            )
            if not page_data:
                break
            events.extend(page_data)
            if len(page_data) < 100:
                break
        return events

    async def get_commit_activity(self, owner: str, repo: str) -> list[dict]:
        return await self._get(f"/repos/{owner}/{repo}/stats/commit_activity") or []

    async def check_file_exists(self, owner: str, repo: str, path: str) -> bool:
        try:
            await self._get(f"/repos/{owner}/{repo}/contents/{path}")
            return True
        except ValueError:
            return False

    async def get_workflows(self, owner: str, repo: str) -> list[dict]:
        data = await self._get(f"/repos/{owner}/{repo}/actions/workflows")
        if isinstance(data, dict):
            return data.get("workflows", [])
        return []

    async def get_issues(self, owner: str, repo: str, state: str = "closed") -> list[dict]:
        data = await self._get(
            f"/repos/{owner}/{repo}/issues",
            params={"state": state, "per_page": 30},
        )
        return data or []

    async def get_pulls(self, owner: str, repo: str, state: str = "closed") -> list[dict]:
        data = await self._get(
            f"/repos/{owner}/{repo}/pulls",
            params={"state": state, "per_page": 30},
        )
        return data or []

    async def get_rate_limit(self) -> dict:
        return await self._get("/rate_limit")

    async def close(self):
        await self._client.aclose()

# Singleton instance
github_client = GitHubClient()