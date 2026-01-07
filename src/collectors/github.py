"""GitHub repository release collector."""

import asyncio
from datetime import datetime, timedelta
from typing import Any

import httpx

from ..config import get_settings
from ..storage.models import GitHubRelease
from .base import BaseCollector, RateLimiter


# Notable AI/ML repositories to track
DEFAULT_REPOS = [
    # OpenAI
    ("openai", "openai-python"),
    ("openai", "whisper"),
    ("openai", "CLIP"),
    ("openai", "tiktoken"),
    # Anthropic
    ("anthropics", "anthropic-sdk-python"),
    ("anthropics", "courses"),
    # Hugging Face
    ("huggingface", "transformers"),
    ("huggingface", "diffusers"),
    ("huggingface", "datasets"),
    ("huggingface", "accelerate"),
    ("huggingface", "peft"),
    # PyTorch
    ("pytorch", "pytorch"),
    ("pytorch", "torchvision"),
    # Meta
    ("facebookresearch", "llama"),
    ("facebookresearch", "segment-anything"),
    ("facebookresearch", "detectron2"),
    # Google
    ("google", "jax"),
    ("google-research", "bert"),
    # LangChain
    ("langchain-ai", "langchain"),
    ("langchain-ai", "langgraph"),
    # Other notable repos
    ("microsoft", "DeepSpeed"),
    ("microsoft", "JARVIS"),
    ("NVIDIA", "NeMo"),
    ("ggerganov", "llama.cpp"),
    ("ollama", "ollama"),
    ("lm-sys", "FastChat"),
    ("vllm-project", "vllm"),
    ("guidance-ai", "guidance"),
    ("run-llama", "llama_index"),
]


class GitHubCollector(BaseCollector[GitHubRelease]):
    """Collector for GitHub repository releases."""

    name = "github"
    content_type = "release"

    def __init__(self, repos: list[tuple[str, str]] | None = None):
        """Initialize the GitHub collector.

        Args:
            repos: List of (owner, repo) tuples to track
        """
        super().__init__()
        self.settings = get_settings()
        self.repos = repos or DEFAULT_REPOS
        self.rate_limiter = RateLimiter(calls_per_second=1.0)
        self._client: httpx.AsyncClient | None = None

    @property
    def client(self) -> httpx.AsyncClient:
        """Get or create the HTTP client."""
        if self._client is None:
            headers = {
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
            }
            if self.settings.github_token:
                headers["Authorization"] = f"Bearer {self.settings.github_token}"

            self._client = httpx.AsyncClient(
                base_url="https://api.github.com",
                headers=headers,
                timeout=30.0,
            )
        return self._client

    async def is_available(self) -> bool:
        """GitHub API is available without auth (but rate limited)."""
        return True

    async def collect(
        self,
        repos: list[tuple[str, str]] | None = None,
        days_back: int = 7,
        include_prereleases: bool = False,
    ) -> list[GitHubRelease]:
        """Collect releases from tracked repositories.

        Args:
            repos: List of (owner, repo) tuples (default: self.repos)
            days_back: Number of days to look back
            include_prereleases: Whether to include prerelease versions

        Returns:
            List of GitHubRelease objects
        """
        repos_to_check = repos or self.repos
        releases: list[GitHubRelease] = []
        cutoff = datetime.utcnow() - timedelta(days=days_back)

        for owner, repo in repos_to_check:
            try:
                repo_releases = await self._get_repo_releases(
                    owner, repo, cutoff, include_prereleases
                )
                releases.extend(repo_releases)
            except httpx.HTTPError as e:
                self.logger.error(f"Error fetching releases for {owner}/{repo}: {e}")
                continue

        self.logger.info(f"Collected {len(releases)} releases from {len(repos_to_check)} repos")
        return releases

    async def _get_repo_releases(
        self,
        owner: str,
        repo: str,
        cutoff: datetime,
        include_prereleases: bool,
    ) -> list[GitHubRelease]:
        """Get releases for a single repository.

        Args:
            owner: Repository owner
            repo: Repository name
            cutoff: Only include releases after this date
            include_prereleases: Whether to include prereleases

        Returns:
            List of GitHubRelease objects
        """
        await self.rate_limiter.acquire()

        # Get releases
        response = await self.client.get(
            f"/repos/{owner}/{repo}/releases",
            params={"per_page": 10},
        )
        response.raise_for_status()

        releases_data = response.json()
        releases: list[GitHubRelease] = []

        # Get repo info for stars/forks
        await self.rate_limiter.acquire()
        repo_response = await self.client.get(f"/repos/{owner}/{repo}")
        repo_info = repo_response.json() if repo_response.is_success else {}
        stars = repo_info.get("stargazers_count", 0)
        forks = repo_info.get("forks_count", 0)

        for release_data in releases_data:
            # Skip prereleases if not wanted
            if release_data.get("prerelease") and not include_prereleases:
                continue

            # Parse published date
            published_at = None
            if release_data.get("published_at"):
                published_at = datetime.fromisoformat(
                    release_data["published_at"].replace("Z", "+00:00")
                ).replace(tzinfo=None)

                # Skip if before cutoff
                if published_at < cutoff:
                    continue

            release = GitHubRelease(
                repo_owner=owner,
                repo_name=repo,
                release_tag=release_data["tag_name"],
                release_name=release_data.get("name"),
                body=release_data.get("body"),
                html_url=release_data["html_url"],
                published_at=published_at,
                is_prerelease=release_data.get("prerelease", False),
                stars=stars,
                forks=forks,
            )
            releases.append(release)

        return releases

    async def get_repo_info(self, owner: str, repo: str) -> dict[str, Any]:
        """Get repository information.

        Args:
            owner: Repository owner
            repo: Repository name

        Returns:
            Repository info dict
        """
        await self.rate_limiter.acquire()

        response = await self.client.get(f"/repos/{owner}/{repo}")
        response.raise_for_status()
        return response.json()

    async def search_repos(
        self,
        query: str,
        sort: str = "stars",
        max_results: int = 30,
    ) -> list[dict[str, Any]]:
        """Search for repositories.

        Args:
            query: Search query
            sort: Sort by (stars, forks, updated)
            max_results: Maximum results to return

        Returns:
            List of repository info dicts
        """
        await self.rate_limiter.acquire()

        response = await self.client.get(
            "/search/repositories",
            params={
                "q": query,
                "sort": sort,
                "order": "desc",
                "per_page": min(max_results, 100),
            },
        )
        response.raise_for_status()

        data = response.json()
        return data.get("items", [])

    async def close(self) -> None:
        """Close the HTTP client."""
        if self._client:
            await self._client.aclose()
            self._client = None
