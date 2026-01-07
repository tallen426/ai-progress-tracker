"""Content deduplication for AI Progress Tracker."""

import hashlib
import logging
import re
from typing import Any

from ..storage.models import BlogPost, ContentItem, Paper, RSSItem, Tweet

logger = logging.getLogger(__name__)


class Deduplicator:
    """Deduplicates content across different sources."""

    def __init__(self, similarity_threshold: float = 0.85):
        """Initialize the deduplicator.

        Args:
            similarity_threshold: Minimum similarity for items to be considered duplicates
        """
        self.similarity_threshold = similarity_threshold
        self._seen_hashes: set[str] = set()
        self._seen_arxiv_ids: set[str] = set()
        self._seen_urls: set[str] = set()
        self._seen_tweet_ids: set[str] = set()

    def reset(self) -> None:
        """Reset deduplication state."""
        self._seen_hashes.clear()
        self._seen_arxiv_ids.clear()
        self._seen_urls.clear()
        self._seen_tweet_ids.clear()

    def is_duplicate(self, item: ContentItem) -> bool:
        """Check if a content item is a duplicate.

        Args:
            item: Content item to check

        Returns:
            True if the item is a duplicate
        """
        if isinstance(item, Paper):
            return self._is_duplicate_paper(item)
        elif isinstance(item, Tweet):
            return self._is_duplicate_tweet(item)
        elif isinstance(item, BlogPost):
            return self._is_duplicate_blog(item)
        elif isinstance(item, RSSItem):
            return self._is_duplicate_rss(item)
        else:
            # Generic content hash check
            content_hash = self._content_hash(str(item.model_dump()))
            if content_hash in self._seen_hashes:
                return True
            self._seen_hashes.add(content_hash)
            return False

    def _is_duplicate_paper(self, paper: Paper) -> bool:
        """Check if a paper is a duplicate.

        Args:
            paper: Paper to check

        Returns:
            True if duplicate
        """
        # Check by Arxiv ID (primary identifier)
        if paper.arxiv_id:
            arxiv_id = self._normalize_arxiv_id(paper.arxiv_id)
            if arxiv_id in self._seen_arxiv_ids:
                return True
            self._seen_arxiv_ids.add(arxiv_id)

        # Check by URL
        if paper.source_url:
            url = self._normalize_url(paper.source_url)
            if url in self._seen_urls:
                return True
            self._seen_urls.add(url)

        # Check by title hash
        if paper.title:
            title_hash = self._content_hash(self._normalize_title(paper.title))
            if title_hash in self._seen_hashes:
                return True
            self._seen_hashes.add(title_hash)

        return False

    def _is_duplicate_tweet(self, tweet: Tweet) -> bool:
        """Check if a tweet is a duplicate.

        Args:
            tweet: Tweet to check

        Returns:
            True if duplicate
        """
        # Check by tweet ID (primary identifier)
        if tweet.tweet_id:
            if tweet.tweet_id in self._seen_tweet_ids:
                return True
            self._seen_tweet_ids.add(tweet.tweet_id)
            return False

        # Fallback to content hash
        content_hash = self._content_hash(tweet.content)
        if content_hash in self._seen_hashes:
            return True
        self._seen_hashes.add(content_hash)
        return False

    def _is_duplicate_blog(self, post: BlogPost) -> bool:
        """Check if a blog post is a duplicate.

        Args:
            post: Blog post to check

        Returns:
            True if duplicate
        """
        # Check by URL (primary identifier)
        if post.url:
            url = self._normalize_url(post.url)
            if url in self._seen_urls:
                return True
            self._seen_urls.add(url)
            return False

        # Fallback to title hash
        if post.title:
            title_hash = self._content_hash(self._normalize_title(post.title))
            if title_hash in self._seen_hashes:
                return True
            self._seen_hashes.add(title_hash)
            return False

        return False

    def _is_duplicate_rss(self, item: RSSItem) -> bool:
        """Check if an RSS item is a duplicate.

        Args:
            item: RSS item to check

        Returns:
            True if duplicate
        """
        # Check by URL (primary identifier)
        if item.item_url:
            url = self._normalize_url(item.item_url)
            if url in self._seen_urls:
                return True
            self._seen_urls.add(url)
            return False

        # Fallback to title + description hash
        content = f"{item.title}:{item.description or ''}"
        content_hash = self._content_hash(content)
        if content_hash in self._seen_hashes:
            return True
        self._seen_hashes.add(content_hash)
        return False

    def deduplicate_list(self, items: list[ContentItem]) -> list[ContentItem]:
        """Deduplicate a list of content items.

        Args:
            items: List of content items

        Returns:
            Deduplicated list
        """
        unique_items = []
        for item in items:
            if not self.is_duplicate(item):
                unique_items.append(item)

        logger.info(f"Deduplicated {len(items)} items to {len(unique_items)} unique items")
        return unique_items

    def find_duplicates(self, items: list[ContentItem]) -> list[list[ContentItem]]:
        """Find groups of duplicate content items.

        Args:
            items: List of content items

        Returns:
            List of duplicate groups (each group is a list of similar items)
        """
        groups: dict[str, list[ContentItem]] = {}

        for item in items:
            key = self._get_dedup_key(item)
            if key not in groups:
                groups[key] = []
            groups[key].append(item)

        # Return only groups with duplicates
        return [group for group in groups.values() if len(group) > 1]

    def _get_dedup_key(self, item: ContentItem) -> str:
        """Get a deduplication key for an item.

        Args:
            item: Content item

        Returns:
            Deduplication key string
        """
        if isinstance(item, Paper):
            if item.arxiv_id:
                return f"arxiv:{self._normalize_arxiv_id(item.arxiv_id)}"
            return f"title:{self._content_hash(self._normalize_title(item.title))}"

        elif isinstance(item, Tweet):
            return f"tweet:{item.tweet_id}"

        elif isinstance(item, BlogPost):
            return f"url:{self._normalize_url(item.url)}"

        elif isinstance(item, RSSItem):
            return f"url:{self._normalize_url(item.item_url)}"

        else:
            return f"hash:{self._content_hash(str(item.model_dump()))}"

    def _content_hash(self, content: str) -> str:
        """Generate a hash of content.

        Args:
            content: Content string

        Returns:
            SHA256 hash of normalized content
        """
        normalized = content.lower().strip()
        return hashlib.sha256(normalized.encode()).hexdigest()[:16]

    def _normalize_arxiv_id(self, arxiv_id: str) -> str:
        """Normalize an Arxiv ID.

        Args:
            arxiv_id: Arxiv ID possibly with version

        Returns:
            Normalized Arxiv ID without version
        """
        # Remove version suffix (e.g., "2301.00001v2" -> "2301.00001")
        match = re.match(r"(\d{4}\.\d{4,5})(?:v\d+)?", arxiv_id)
        if match:
            return match.group(1)
        return arxiv_id

    def _normalize_url(self, url: str) -> str:
        """Normalize a URL for deduplication.

        Args:
            url: URL string

        Returns:
            Normalized URL
        """
        # Remove protocol
        url = re.sub(r"^https?://", "", url)
        # Remove www.
        url = re.sub(r"^www\.", "", url)
        # Remove trailing slash
        url = url.rstrip("/")
        # Remove query parameters and fragments for some domains
        if "arxiv.org" in url or "doi.org" in url:
            url = url.split("?")[0].split("#")[0]
        return url.lower()

    def _normalize_title(self, title: str) -> str:
        """Normalize a title for comparison.

        Args:
            title: Title string

        Returns:
            Normalized title
        """
        # Lowercase
        title = title.lower()
        # Remove special characters
        title = re.sub(r"[^\w\s]", "", title)
        # Collapse whitespace
        title = re.sub(r"\s+", " ", title)
        return title.strip()


def find_related_content(
    papers: list[Paper],
    tweets: list[Tweet],
    blogs: list[BlogPost],
) -> list[dict[str, Any]]:
    """Find content that references the same papers.

    Args:
        papers: List of papers
        tweets: List of tweets
        blogs: List of blog posts

    Returns:
        List of related content groups
    """
    # Build paper lookup by arxiv ID
    paper_lookup: dict[str, Paper] = {}
    for paper in papers:
        if paper.arxiv_id:
            paper_lookup[paper.arxiv_id] = paper

    # Group content by referenced papers
    paper_references: dict[str, dict[str, list[Any]]] = {}

    for paper in papers:
        if paper.arxiv_id:
            if paper.arxiv_id not in paper_references:
                paper_references[paper.arxiv_id] = {
                    "paper": paper,
                    "tweets": [],
                    "blogs": [],
                }

    # Find tweets referencing papers
    for tweet in tweets:
        for arxiv_id in tweet.referenced_papers:
            normalized = re.match(r"(\d{4}\.\d{4,5})", arxiv_id)
            if normalized:
                aid = normalized.group(1)
                if aid in paper_references:
                    paper_references[aid]["tweets"].append(tweet)

    # Find blogs referencing papers (by URL matching)
    for blog in blogs:
        content = f"{blog.title} {blog.content or ''}"
        for arxiv_id in paper_lookup:
            if arxiv_id in content:
                paper_references[arxiv_id]["blogs"].append(blog)

    # Return groups that have related content
    return [
        group for group in paper_references.values()
        if group["tweets"] or group["blogs"]
    ]
