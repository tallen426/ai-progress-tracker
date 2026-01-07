"""Lab blog scraper for AI research labs."""

import asyncio
import re
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup

from ..storage.models import BlogPost
from .base import BaseCollector, RateLimiter


# Lab blog configurations
LAB_BLOGS = [
    {
        "name": "OpenAI",
        "url": "https://openai.com/blog",
        "base_url": "https://openai.com",
        "article_selector": "article",
        "title_selector": "h3",
        "link_selector": "a",
        "date_selector": "time",
    },
    {
        "name": "Anthropic",
        "url": "https://www.anthropic.com/research",
        "base_url": "https://www.anthropic.com",
        "article_selector": "article, .post-card, [class*='card']",
        "title_selector": "h2, h3, [class*='title']",
        "link_selector": "a",
        "date_selector": "time, [class*='date']",
    },
    {
        "name": "DeepMind",
        "url": "https://deepmind.google/discover/blog/",
        "base_url": "https://deepmind.google",
        "article_selector": "article, .blog-post, [class*='card']",
        "title_selector": "h2, h3, [class*='title']",
        "link_selector": "a",
        "date_selector": "time, [class*='date']",
    },
    {
        "name": "Meta AI",
        "url": "https://ai.meta.com/blog/",
        "base_url": "https://ai.meta.com",
        "article_selector": "article, .blog-post, [class*='card']",
        "title_selector": "h2, h3, [class*='title']",
        "link_selector": "a",
        "date_selector": "time, [class*='date']",
    },
    {
        "name": "Google AI",
        "url": "https://blog.google/technology/ai/",
        "base_url": "https://blog.google",
        "article_selector": "article, .article-card",
        "title_selector": "h2, h3, [class*='title']",
        "link_selector": "a",
        "date_selector": "time, [class*='date']",
    },
]


class LabBlogCollector(BaseCollector[BlogPost]):
    """Collector for AI lab blog posts via web scraping."""

    name = "lab_blogs"
    content_type = "blog_post"

    def __init__(self, blogs: list[dict[str, str]] | None = None):
        """Initialize the lab blog collector.

        Args:
            blogs: List of blog configurations
        """
        super().__init__()
        self.blogs = blogs or LAB_BLOGS
        self.rate_limiter = RateLimiter(calls_per_second=0.5)  # Be nice to servers
        self._client: httpx.AsyncClient | None = None

    @property
    def client(self) -> httpx.AsyncClient:
        """Get or create the HTTP client."""
        if self._client is None:
            self._client = httpx.AsyncClient(
                timeout=30.0,
                follow_redirects=True,
                headers={
                    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
                    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
                    "Accept-Language": "en-US,en;q=0.5",
                },
            )
        return self._client

    async def is_available(self) -> bool:
        """Lab blog scraping is always available."""
        return True

    async def collect(
        self,
        blogs: list[dict[str, str]] | None = None,
        days_back: int = 7,
    ) -> list[BlogPost]:
        """Collect blog posts from AI lab blogs.

        Args:
            blogs: List of blog configurations (default: self.blogs)
            days_back: Number of days to look back

        Returns:
            List of BlogPost objects
        """
        blogs_to_scrape = blogs or self.blogs
        posts: list[BlogPost] = []
        cutoff = datetime.utcnow() - timedelta(days=days_back)

        for blog_config in blogs_to_scrape:
            try:
                blog_posts = await self._scrape_blog(blog_config, cutoff)
                posts.extend(blog_posts)
            except Exception as e:
                self.logger.error(f"Error scraping {blog_config['name']}: {e}")
                continue

        self.logger.info(f"Collected {len(posts)} blog posts from {len(blogs_to_scrape)} blogs")
        return posts

    async def _scrape_blog(
        self,
        config: dict[str, str],
        cutoff: datetime,
    ) -> list[BlogPost]:
        """Scrape a single blog.

        Args:
            config: Blog configuration dict
            cutoff: Only include posts after this date

        Returns:
            List of BlogPost objects
        """
        await self.rate_limiter.acquire()

        try:
            response = await self.client.get(config["url"])
            response.raise_for_status()
        except httpx.HTTPError as e:
            self.logger.error(f"HTTP error fetching {config['url']}: {e}")
            return []

        soup = BeautifulSoup(response.text, "lxml")
        posts: list[BlogPost] = []

        # Find article elements
        articles = soup.select(config.get("article_selector", "article"))

        for article in articles[:20]:  # Limit to recent posts
            try:
                post = self._parse_article(article, config, cutoff)
                if post:
                    posts.append(post)
            except Exception as e:
                self.logger.debug(f"Error parsing article: {e}")
                continue

        return posts

    def _parse_article(
        self,
        article: BeautifulSoup,
        config: dict[str, str],
        cutoff: datetime,
    ) -> BlogPost | None:
        """Parse a single article element.

        Args:
            article: BeautifulSoup element
            config: Blog configuration
            cutoff: Date cutoff

        Returns:
            BlogPost or None if unparseable
        """
        # Extract title
        title_elem = article.select_one(config.get("title_selector", "h2, h3"))
        if not title_elem:
            return None
        title = title_elem.get_text(strip=True)

        if not title:
            return None

        # Extract link
        link_elem = article.select_one(config.get("link_selector", "a"))
        url = ""
        if link_elem and link_elem.get("href"):
            url = link_elem["href"]
            if not url.startswith("http"):
                url = urljoin(config.get("base_url", ""), url)

        if not url:
            return None

        # Extract date
        published_date = None
        date_elem = article.select_one(config.get("date_selector", "time"))
        if date_elem:
            date_str = date_elem.get("datetime") or date_elem.get_text(strip=True)
            published_date = self._parse_date(date_str)

        # Skip if before cutoff (but include if no date found)
        if published_date and published_date < cutoff:
            return None

        # Extract description/excerpt
        description = None
        desc_elem = article.select_one("p, [class*='excerpt'], [class*='description']")
        if desc_elem:
            description = desc_elem.get_text(strip=True)

        return BlogPost(
            source=config["name"].lower(),
            url=url,
            title=title,
            content=description,
            published_date=published_date,
        )

    def _parse_date(self, date_str: str) -> datetime | None:
        """Parse a date string.

        Args:
            date_str: Date string in various formats

        Returns:
            Datetime or None if unparseable
        """
        if not date_str:
            return None

        # Common date formats
        formats = [
            "%Y-%m-%d",
            "%Y-%m-%dT%H:%M:%S",
            "%Y-%m-%dT%H:%M:%SZ",
            "%Y-%m-%dT%H:%M:%S.%fZ",
            "%B %d, %Y",
            "%b %d, %Y",
            "%d %B %Y",
            "%d %b %Y",
            "%m/%d/%Y",
        ]

        # Clean the date string
        date_str = date_str.strip()

        # Try each format
        for fmt in formats:
            try:
                return datetime.strptime(date_str, fmt)
            except ValueError:
                continue

        # Try to extract just the date part
        date_match = re.search(r"(\d{4}-\d{2}-\d{2})", date_str)
        if date_match:
            try:
                return datetime.strptime(date_match.group(1), "%Y-%m-%d")
            except ValueError:
                pass

        return None

    async def fetch_post_content(self, url: str) -> str | None:
        """Fetch the full content of a blog post.

        Args:
            url: URL of the blog post

        Returns:
            Text content or None
        """
        await self.rate_limiter.acquire()

        try:
            response = await self.client.get(url)
            response.raise_for_status()
        except httpx.HTTPError as e:
            self.logger.error(f"Error fetching {url}: {e}")
            return None

        soup = BeautifulSoup(response.text, "lxml")

        # Try to find main content
        content_selectors = [
            "article",
            "main",
            "[class*='content']",
            "[class*='post']",
            "[class*='article']",
        ]

        for selector in content_selectors:
            content_elem = soup.select_one(selector)
            if content_elem:
                # Remove script and style elements
                for elem in content_elem.select("script, style, nav, header, footer"):
                    elem.decompose()

                text = content_elem.get_text(separator="\n", strip=True)
                if len(text) > 200:  # Reasonable minimum
                    return text

        return None

    async def close(self) -> None:
        """Close the HTTP client."""
        if self._client:
            await self._client.aclose()
            self._client = None
