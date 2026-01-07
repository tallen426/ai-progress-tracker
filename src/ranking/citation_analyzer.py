"""Citation analysis using Semantic Scholar API."""

import asyncio
import logging
from datetime import datetime
from typing import Any

import httpx

from ..collectors.base import RateLimiter
from ..config import get_settings
from ..storage.models import Researcher

logger = logging.getLogger(__name__)


class CitationAnalyzer:
    """Analyzer for citation metrics using Semantic Scholar API."""

    BASE_URL = "https://api.semanticscholar.org/graph/v1"

    def __init__(self):
        """Initialize the citation analyzer."""
        self.settings = get_settings()
        self.rate_limiter = RateLimiter(
            # 100 requests per 5 minutes without key, 1000 with key
            calls_per_second=0.3 if not self.settings.semantic_scholar_api_key else 3.0
        )
        self._client: httpx.AsyncClient | None = None

    @property
    def client(self) -> httpx.AsyncClient:
        """Get or create the HTTP client."""
        if self._client is None:
            headers = {}
            if self.settings.semantic_scholar_api_key:
                headers["x-api-key"] = self.settings.semantic_scholar_api_key

            self._client = httpx.AsyncClient(
                base_url=self.BASE_URL,
                headers=headers,
                timeout=30.0,
            )
        return self._client

    async def get_author_metrics(self, semantic_scholar_id: str) -> dict[str, Any]:
        """Get citation metrics for an author.

        Args:
            semantic_scholar_id: Semantic Scholar author ID

        Returns:
            Dict with h_index, citation_count, paper_count, etc.
        """
        await self.rate_limiter.acquire()

        try:
            response = await self.client.get(
                f"/author/{semantic_scholar_id}",
                params={
                    "fields": "authorId,name,affiliations,paperCount,citationCount,hIndex",
                },
            )
            response.raise_for_status()
            data = response.json()

            return {
                "semantic_scholar_id": data.get("authorId"),
                "name": data.get("name"),
                "affiliations": data.get("affiliations", []),
                "paper_count": data.get("paperCount", 0),
                "citation_count": data.get("citationCount", 0),
                "h_index": data.get("hIndex", 0),
            }
        except httpx.HTTPError as e:
            return {"error": str(e)}

    async def search_author(self, name: str) -> list[dict[str, Any]]:
        """Search for an author by name.

        Args:
            name: Author name to search

        Returns:
            List of matching author records
        """
        await self.rate_limiter.acquire()

        try:
            response = await self.client.get(
                "/author/search",
                params={
                    "query": name,
                    "fields": "authorId,name,affiliations,paperCount,citationCount,hIndex",
                    "limit": 10,
                },
            )
            response.raise_for_status()
            data = response.json()
            return data.get("data", [])
        except httpx.HTTPError:
            return []

    async def get_author_papers(
        self,
        semantic_scholar_id: str,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        """Get papers by an author.

        Args:
            semantic_scholar_id: Semantic Scholar author ID
            limit: Maximum papers to return

        Returns:
            List of paper records
        """
        await self.rate_limiter.acquire()

        try:
            response = await self.client.get(
                f"/author/{semantic_scholar_id}/papers",
                params={
                    "fields": "paperId,title,year,citationCount,influentialCitationCount,venue,authors",
                    "limit": limit,
                },
            )
            response.raise_for_status()
            data = response.json()
            return data.get("data", [])
        except httpx.HTTPError:
            return []

    async def get_paper_details(self, paper_id: str) -> dict[str, Any] | None:
        """Get details for a paper.

        Args:
            paper_id: Semantic Scholar paper ID or Arxiv ID (with arxiv: prefix)

        Returns:
            Paper details dict or None
        """
        await self.rate_limiter.acquire()

        try:
            response = await self.client.get(
                f"/paper/{paper_id}",
                params={
                    "fields": "paperId,title,abstract,year,citationCount,influentialCitationCount,venue,authors,externalIds",
                },
            )
            response.raise_for_status()
            return response.json()
        except httpx.HTTPError:
            return None

    async def get_paper_by_arxiv_id(self, arxiv_id: str) -> dict[str, Any] | None:
        """Get paper details by Arxiv ID.

        Args:
            arxiv_id: Arxiv paper ID (e.g., "2301.00001")

        Returns:
            Paper details dict or None
        """
        return await self.get_paper_details(f"ARXIV:{arxiv_id}")

    async def get_recent_citations(
        self,
        semantic_scholar_id: str,
        years: int = 2,
    ) -> int:
        """Get citation count for recent papers only.

        Args:
            semantic_scholar_id: Semantic Scholar author ID
            years: Number of recent years to consider

        Returns:
            Total citations for papers in the time window
        """
        papers = await self.get_author_papers(semantic_scholar_id, limit=200)
        current_year = datetime.utcnow().year
        cutoff_year = current_year - years

        recent_citations = 0
        for paper in papers:
            if paper.get("year") and paper["year"] >= cutoff_year:
                recent_citations += paper.get("citationCount", 0)

        return recent_citations

    async def calculate_citation_score(self, researcher: Researcher) -> float:
        """Calculate normalized citation score for a researcher.

        Score combines h-index and recent citation impact.

        Args:
            researcher: Researcher object

        Returns:
            Normalized citation score (0-1)
        """
        if not researcher.semantic_scholar_id:
            return 0.0

        metrics = await self.get_author_metrics(researcher.semantic_scholar_id)

        if "error" in metrics:
            return 0.0

        h_index = metrics.get("h_index", 0)
        total_citations = metrics.get("citation_count", 0)

        # Get recent citations
        recent_citations = await self.get_recent_citations(
            researcher.semantic_scholar_id, years=2
        )

        # Normalize components (rough heuristics based on top AI researchers)
        # Top researchers have h-index ~100+, citations ~100,000+
        normalized_h = min(h_index / 100.0, 1.0)
        normalized_total = min(total_citations / 100000.0, 1.0)
        normalized_recent = min(recent_citations / 10000.0, 1.0)

        # Weighted combination favoring recent impact
        score = (
            0.3 * normalized_h
            + 0.3 * normalized_total
            + 0.4 * normalized_recent
        )

        return min(score, 1.0)

    async def batch_get_author_metrics(
        self,
        researcher_ids: list[str],
    ) -> dict[str, dict[str, Any]]:
        """Get metrics for multiple authors.

        Args:
            researcher_ids: List of Semantic Scholar author IDs

        Returns:
            Dict mapping author ID to metrics
        """
        results = {}

        # Process in batches to respect rate limits
        for author_id in researcher_ids:
            metrics = await self.get_author_metrics(author_id)
            results[author_id] = metrics

        return results

    async def close(self) -> None:
        """Close the HTTP client."""
        if self._client:
            await self._client.aclose()
            self._client = None
