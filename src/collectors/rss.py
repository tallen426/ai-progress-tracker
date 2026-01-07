"""RSS feed collector."""

import asyncio
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from typing import Any
from time import mktime

import feedparser
import httpx

from ..storage.models import RSSItem
from .base import BaseCollector, RateLimiter


# Default AI/ML RSS feeds to track
DEFAULT_FEEDS = [
    {
        "name": "Papers With Code",
        "url": "https://paperswithcode.com/rss",
    },
    {
        "name": "Import AI",
        "url": "https://importai.substack.com/feed",
    },
    {
        "name": "The Gradient",
        "url": "https://thegradient.pub/rss/",
    },
    {
        "name": "Distill",
        "url": "https://distill.pub/rss.xml",
    },
    {
        "name": "Machine Learning Mastery",
        "url": "https://machinelearningmastery.com/feed/",
    },
    {
        "name": "Towards Data Science",
        "url": "https://towardsdatascience.com/feed",
    },
    {
        "name": "Google AI Blog",
        "url": "https://blog.google/technology/ai/rss/",
    },
    {
        "name": "BAIR Blog",
        "url": "https://bair.berkeley.edu/blog/feed.xml",
    },
]


class RSSCollector(BaseCollector[RSSItem]):
    """Collector for RSS feed items."""

    name = "rss"
    content_type = "rss_item"

    def __init__(self, feeds: list[dict[str, str]] | None = None):
        """Initialize the RSS collector.

        Args:
            feeds: List of feed dicts with 'name' and 'url' keys
        """
        super().__init__()
        self.feeds = feeds or DEFAULT_FEEDS
        self.rate_limiter = RateLimiter(calls_per_second=2.0)
        self._client: httpx.AsyncClient | None = None

    @property
    def client(self) -> httpx.AsyncClient:
        """Get or create the HTTP client."""
        if self._client is None:
            self._client = httpx.AsyncClient(
                timeout=30.0,
                follow_redirects=True,
                headers={
                    "User-Agent": "AI-Progress-Tracker/1.0 (RSS Reader)",
                },
            )
        return self._client

    async def is_available(self) -> bool:
        """RSS feeds are always available (no auth required)."""
        return True

    async def collect(
        self,
        feeds: list[dict[str, str]] | None = None,
        days_back: int = 7,
    ) -> list[RSSItem]:
        """Collect items from RSS feeds.

        Args:
            feeds: List of feed dicts (default: self.feeds)
            days_back: Number of days to look back

        Returns:
            List of RSSItem objects
        """
        feeds_to_check = feeds or self.feeds
        items: list[RSSItem] = []
        cutoff = datetime.utcnow() - timedelta(days=days_back)

        for feed_info in feeds_to_check:
            try:
                feed_items = await self._parse_feed(
                    feed_info["name"],
                    feed_info["url"],
                    cutoff,
                )
                items.extend(feed_items)
            except Exception as e:
                self.logger.error(f"Error parsing feed {feed_info['name']}: {e}")
                continue

        self.logger.info(f"Collected {len(items)} items from {len(feeds_to_check)} feeds")
        return items

    async def _parse_feed(
        self,
        feed_name: str,
        feed_url: str,
        cutoff: datetime,
    ) -> list[RSSItem]:
        """Parse a single RSS feed.

        Args:
            feed_name: Display name for the feed
            feed_url: URL of the RSS feed
            cutoff: Only include items after this date

        Returns:
            List of RSSItem objects
        """
        await self.rate_limiter.acquire()

        # Fetch feed content
        try:
            response = await self.client.get(feed_url)
            response.raise_for_status()
            feed_content = response.text
        except httpx.HTTPError as e:
            self.logger.error(f"HTTP error fetching {feed_url}: {e}")
            return []

        # Parse with feedparser (synchronous, run in thread)
        feed = await asyncio.get_event_loop().run_in_executor(
            None,
            lambda: feedparser.parse(feed_content),
        )

        if feed.bozo and not feed.entries:
            self.logger.warning(f"Feed {feed_name} has errors: {feed.bozo_exception}")
            return []

        items: list[RSSItem] = []

        for entry in feed.entries:
            # Parse published date
            published_date = self._parse_date(entry)
            if published_date and published_date < cutoff:
                continue

            # Extract authors
            authors = []
            if hasattr(entry, "author"):
                authors = [entry.author]
            elif hasattr(entry, "authors"):
                authors = [a.get("name", "") for a in entry.authors if a.get("name")]

            item = RSSItem(
                feed_name=feed_name,
                feed_url=feed_url,
                item_url=entry.get("link", ""),
                title=entry.get("title", "Untitled"),
                description=self._clean_html(entry.get("summary") or entry.get("description", "")),
                authors=authors,
                published_date=published_date,
            )
            items.append(item)

        return items

    def _parse_date(self, entry: Any) -> datetime | None:
        """Parse date from feed entry.

        Args:
            entry: Feedparser entry object

        Returns:
            Datetime or None if unparseable
        """
        # Try various date fields
        for field in ["published_parsed", "updated_parsed", "created_parsed"]:
            if hasattr(entry, field) and getattr(entry, field):
                try:
                    time_tuple = getattr(entry, field)
                    return datetime.fromtimestamp(mktime(time_tuple))
                except (ValueError, TypeError, OverflowError):
                    continue

        # Try string date fields
        for field in ["published", "updated", "created"]:
            if hasattr(entry, field) and getattr(entry, field):
                try:
                    return parsedate_to_datetime(getattr(entry, field)).replace(tzinfo=None)
                except (ValueError, TypeError):
                    continue

        return None

    def _clean_html(self, text: str) -> str:
        """Remove HTML tags from text.

        Args:
            text: Text possibly containing HTML

        Returns:
            Cleaned text
        """
        import re

        # Remove HTML tags
        clean = re.sub(r"<[^>]+>", "", text)
        # Decode common entities
        clean = clean.replace("&nbsp;", " ")
        clean = clean.replace("&amp;", "&")
        clean = clean.replace("&lt;", "<")
        clean = clean.replace("&gt;", ">")
        clean = clean.replace("&quot;", '"')
        # Collapse whitespace
        clean = re.sub(r"\s+", " ", clean)
        return clean.strip()

    async def add_feed(self, name: str, url: str) -> None:
        """Add a new feed to track.

        Args:
            name: Display name for the feed
            url: URL of the RSS feed
        """
        self.feeds.append({"name": name, "url": url})

    async def close(self) -> None:
        """Close the HTTP client."""
        if self._client:
            await self._client.aclose()
            self._client = None
