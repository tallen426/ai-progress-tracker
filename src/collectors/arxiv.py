"""Arxiv paper collector."""

import asyncio
import re
from datetime import datetime, timedelta
from typing import Any

import arxiv

from ..config import ARXIV_CATEGORIES, get_settings
from ..storage.models import Paper
from .base import BaseCollector, RateLimiter


class ArxivCollector(BaseCollector[Paper]):
    """Collector for papers from Arxiv."""

    name = "arxiv"
    content_type = "paper"

    def __init__(
        self,
        categories: list[str] | None = None,
        max_results: int | None = None,
    ):
        """Initialize the Arxiv collector.

        Args:
            categories: Arxiv categories to search (default from config)
            max_results: Maximum results per query (default from config)
        """
        super().__init__()
        settings = get_settings()
        self.categories = categories or ARXIV_CATEGORIES
        self.max_results = max_results or settings.arxiv_max_results
        self.rate_limiter = RateLimiter(calls_per_second=0.3)  # ~3 requests per second
        self.client = arxiv.Client()

    async def is_available(self) -> bool:
        """Arxiv API is always available (no auth required)."""
        return True

    async def collect(
        self,
        days_back: int = 1,
        categories: list[str] | None = None,
        search_query: str | None = None,
        author_ids: list[str] | None = None,
    ) -> list[Paper]:
        """Collect papers from Arxiv.

        Args:
            days_back: Number of days to look back
            categories: Arxiv categories to search (overrides instance default)
            search_query: Additional search query string
            author_ids: List of Semantic Scholar author IDs to filter by

        Returns:
            List of Paper objects
        """
        cats = categories or self.categories
        papers: list[Paper] = []

        # Build query
        query_parts = []

        # Category filter
        if cats:
            cat_query = " OR ".join(f"cat:{cat}" for cat in cats)
            query_parts.append(f"({cat_query})")

        # Additional search terms
        if search_query:
            query_parts.append(f"({search_query})")

        # Date filter (submittedDate)
        date_from = (datetime.utcnow() - timedelta(days=days_back)).strftime("%Y%m%d")
        date_to = datetime.utcnow().strftime("%Y%m%d")

        full_query = " AND ".join(query_parts) if query_parts else "cat:cs.AI"

        self.logger.info(f"Searching Arxiv: {full_query}")

        # Run synchronous arxiv client in thread pool
        await self.rate_limiter.acquire()
        results = await asyncio.get_event_loop().run_in_executor(
            None,
            lambda: list(
                self.client.results(
                    arxiv.Search(
                        query=full_query,
                        max_results=self.max_results,
                        sort_by=arxiv.SortCriterion.SubmittedDate,
                        sort_order=arxiv.SortOrder.Descending,
                    )
                )
            ),
        )

        for result in results:
            # Filter by date
            if result.published:
                published_date = result.published.replace(tzinfo=None)
                cutoff = datetime.utcnow() - timedelta(days=days_back)
                if published_date < cutoff:
                    continue

            paper = self._result_to_paper(result)
            papers.append(paper)

        self.logger.info(f"Collected {len(papers)} papers from Arxiv")
        return papers

    async def collect_by_author(self, author_name: str, max_results: int = 20) -> list[Paper]:
        """Collect papers by a specific author.

        Args:
            author_name: Author name to search for
            max_results: Maximum results to return

        Returns:
            List of Paper objects
        """
        query = f'au:"{author_name}"'
        self.logger.info(f"Searching Arxiv for author: {author_name}")

        await self.rate_limiter.acquire()
        results = await asyncio.get_event_loop().run_in_executor(
            None,
            lambda: list(
                self.client.results(
                    arxiv.Search(
                        query=query,
                        max_results=max_results,
                        sort_by=arxiv.SortCriterion.SubmittedDate,
                        sort_order=arxiv.SortOrder.Descending,
                    )
                )
            ),
        )

        papers = [self._result_to_paper(r) for r in results]
        self.logger.info(f"Found {len(papers)} papers by {author_name}")
        return papers

    async def collect_by_ids(self, arxiv_ids: list[str]) -> list[Paper]:
        """Collect specific papers by Arxiv ID.

        Args:
            arxiv_ids: List of Arxiv IDs (e.g., "2301.00001")

        Returns:
            List of Paper objects
        """
        if not arxiv_ids:
            return []

        # Clean IDs (remove version suffix if present)
        clean_ids = [self._clean_arxiv_id(aid) for aid in arxiv_ids]

        self.logger.info(f"Fetching {len(clean_ids)} papers by ID")

        await self.rate_limiter.acquire()
        results = await asyncio.get_event_loop().run_in_executor(
            None,
            lambda: list(
                self.client.results(
                    arxiv.Search(id_list=clean_ids)
                )
            ),
        )

        return [self._result_to_paper(r) for r in results]

    def _result_to_paper(self, result: arxiv.Result) -> Paper:
        """Convert an Arxiv result to a Paper object.

        Args:
            result: Arxiv search result

        Returns:
            Paper object
        """
        # Extract Arxiv ID from entry_id
        arxiv_id = self._extract_arxiv_id(result.entry_id)

        # Get published date
        published_date = None
        if result.published:
            published_date = result.published.replace(tzinfo=None)

        updated_date = None
        if result.updated:
            updated_date = result.updated.replace(tzinfo=None)

        return Paper(
            arxiv_id=arxiv_id,
            doi=result.doi,
            title=result.title.replace("\n", " ").strip(),
            abstract=result.summary.replace("\n", " ").strip() if result.summary else None,
            authors=[author.name for author in result.authors],
            categories=[cat for cat in result.categories],
            published_date=published_date,
            updated_date=updated_date,
            pdf_url=result.pdf_url,
            source_url=result.entry_id,
        )

    def _extract_arxiv_id(self, entry_id: str) -> str:
        """Extract Arxiv ID from entry URL.

        Args:
            entry_id: Full Arxiv entry URL

        Returns:
            Arxiv ID (e.g., "2301.00001v1")
        """
        # entry_id format: http://arxiv.org/abs/2301.00001v1
        match = re.search(r"arxiv\.org/abs/(.+?)(?:v\d+)?$", entry_id)
        if match:
            return match.group(1)
        # Fallback: try to extract ID pattern directly
        match = re.search(r"(\d{4}\.\d{4,5})", entry_id)
        if match:
            return match.group(1)
        return entry_id

    def _clean_arxiv_id(self, arxiv_id: str) -> str:
        """Clean Arxiv ID by removing version suffix.

        Args:
            arxiv_id: Arxiv ID possibly with version

        Returns:
            Arxiv ID without version
        """
        # Remove version suffix (e.g., "2301.00001v2" -> "2301.00001")
        match = re.match(r"(\d{4}\.\d{4,5})(?:v\d+)?", arxiv_id)
        if match:
            return match.group(1)
        return arxiv_id


def extract_arxiv_ids_from_text(text: str) -> list[str]:
    """Extract Arxiv IDs from text (tweets, posts, etc.).

    Args:
        text: Text to search for Arxiv IDs

    Returns:
        List of Arxiv IDs found
    """
    # Match various Arxiv URL formats and raw IDs
    patterns = [
        r"arxiv\.org/abs/(\d{4}\.\d{4,5})",
        r"arxiv\.org/pdf/(\d{4}\.\d{4,5})",
        r"arxiv:(\d{4}\.\d{4,5})",
        r"\b(\d{4}\.\d{4,5})(?:v\d+)?\b",  # Raw ID with optional version
    ]

    ids = set()
    for pattern in patterns:
        matches = re.findall(pattern, text, re.IGNORECASE)
        ids.update(matches)

    return list(ids)
