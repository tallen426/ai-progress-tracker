"""Content clustering for AI Progress Tracker."""

import logging
import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from ..storage.database import Database
from ..storage.models import (
    BlogPost,
    ContentCluster,
    ContentItem,
    GitHubRelease,
    Paper,
    RSSItem,
    Tweet,
)

logger = logging.getLogger(__name__)


@dataclass
class ContentGroup:
    """A group of related content items."""

    primary_item: ContentItem
    primary_type: str
    related_items: list[tuple[str, ContentItem]] = field(default_factory=list)
    total_engagement: int = 0
    arxiv_ids: set[str] = field(default_factory=set)
    urls: set[str] = field(default_factory=set)

    def add_related(self, content_type: str, item: ContentItem) -> None:
        """Add a related item to the group."""
        self.related_items.append((content_type, item))

    @property
    def item_count(self) -> int:
        """Total number of items in the group."""
        return 1 + len(self.related_items)


class ContentClusterer:
    """Clusters related content items together."""

    def __init__(self, db: Database):
        """Initialize the clusterer.

        Args:
            db: Database instance
        """
        self.db = db

    def cluster_content(
        self,
        papers: list[Paper],
        tweets: list[Tweet],
        blogs: list[BlogPost],
        rss_items: list[RSSItem],
        releases: list[GitHubRelease],
    ) -> list[ContentGroup]:
        """Cluster related content from different sources.

        Content is clustered based on:
        - Shared Arxiv IDs
        - Shared URLs
        - Similar titles/topics

        Args:
            papers: List of papers
            tweets: List of tweets
            blogs: List of blog posts
            rss_items: List of RSS items
            releases: List of GitHub releases

        Returns:
            List of ContentGroup objects
        """
        # Index content by identifiers
        arxiv_index: dict[str, list[tuple[str, ContentItem]]] = defaultdict(list)
        url_index: dict[str, list[tuple[str, ContentItem]]] = defaultdict(list)

        # Index papers
        for paper in papers:
            if paper.arxiv_id:
                arxiv_id = self._normalize_arxiv_id(paper.arxiv_id)
                arxiv_index[arxiv_id].append(("paper", paper))
            if paper.source_url:
                url = self._normalize_url(paper.source_url)
                url_index[url].append(("paper", paper))

        # Index tweets
        for tweet in tweets:
            # Extract arxiv IDs from tweet
            for arxiv_id in tweet.referenced_papers:
                arxiv_id = self._normalize_arxiv_id(arxiv_id)
                arxiv_index[arxiv_id].append(("tweet", tweet))

            # Extract URLs
            for url in tweet.urls:
                url = self._normalize_url(url)
                url_index[url].append(("tweet", tweet))

        # Index blog posts
        for blog in blogs:
            # Check for arxiv IDs in content
            arxiv_ids = self._extract_arxiv_ids(f"{blog.title} {blog.content or ''}")
            for arxiv_id in arxiv_ids:
                arxiv_index[arxiv_id].append(("blog", blog))

            if blog.url:
                url = self._normalize_url(blog.url)
                url_index[url].append(("blog", blog))

        # Index RSS items
        for item in rss_items:
            arxiv_ids = self._extract_arxiv_ids(f"{item.title} {item.description or ''}")
            for arxiv_id in arxiv_ids:
                arxiv_index[arxiv_id].append(("rss", item))

            if item.item_url:
                url = self._normalize_url(item.item_url)
                url_index[url].append(("rss", item))

        # Build clusters using union-find
        item_to_cluster: dict[int, int] = {}  # item hash -> cluster id
        clusters: dict[int, ContentGroup] = {}  # cluster id -> group
        next_cluster_id = 0

        def get_item_hash(content_type: str, item: ContentItem) -> int:
            """Generate a unique hash for an item."""
            return hash((content_type, id(item)))

        def merge_clusters(cluster_a: int, cluster_b: int) -> int:
            """Merge two clusters, return the surviving cluster ID."""
            if cluster_a == cluster_b:
                return cluster_a

            # Merge smaller into larger
            if clusters[cluster_a].item_count < clusters[cluster_b].item_count:
                cluster_a, cluster_b = cluster_b, cluster_a

            # Move items from cluster_b to cluster_a
            target = clusters[cluster_a]
            source = clusters[cluster_b]

            # Add primary item of source as related
            target.add_related(source.primary_type, source.primary_item)

            # Add all related items from source
            for content_type, item in source.related_items:
                target.add_related(content_type, item)

            # Merge metadata
            target.arxiv_ids.update(source.arxiv_ids)
            target.urls.update(source.urls)
            target.total_engagement += source.total_engagement

            # Update item_to_cluster for merged items
            for content_type, item in source.related_items:
                item_hash = get_item_hash(content_type, item)
                item_to_cluster[item_hash] = cluster_a

            source_primary_hash = get_item_hash(source.primary_type, source.primary_item)
            item_to_cluster[source_primary_hash] = cluster_a

            # Remove merged cluster
            del clusters[cluster_b]

            return cluster_a

        # Process arxiv index
        for arxiv_id, items in arxiv_index.items():
            if len(items) < 1:
                continue

            cluster_ids_to_merge = set()

            for content_type, item in items:
                item_hash = get_item_hash(content_type, item)

                if item_hash in item_to_cluster:
                    cluster_ids_to_merge.add(item_to_cluster[item_hash])
                else:
                    # Create new cluster for this item
                    group = ContentGroup(
                        primary_item=item,
                        primary_type=content_type,
                        arxiv_ids={arxiv_id},
                        total_engagement=self._get_engagement(item),
                    )
                    clusters[next_cluster_id] = group
                    item_to_cluster[item_hash] = next_cluster_id
                    cluster_ids_to_merge.add(next_cluster_id)
                    next_cluster_id += 1

            # Merge all clusters containing items with this arxiv_id
            if len(cluster_ids_to_merge) > 1:
                cluster_list = list(cluster_ids_to_merge)
                main_cluster = cluster_list[0]
                for other_cluster in cluster_list[1:]:
                    if other_cluster in clusters:
                        main_cluster = merge_clusters(main_cluster, other_cluster)

        # Process URL index (similar logic)
        for url, items in url_index.items():
            if len(items) < 2:  # Need at least 2 items to cluster by URL
                continue

            cluster_ids_to_merge = set()

            for content_type, item in items:
                item_hash = get_item_hash(content_type, item)

                if item_hash in item_to_cluster:
                    cluster_ids_to_merge.add(item_to_cluster[item_hash])

            # Merge clusters if multiple exist for same URL
            if len(cluster_ids_to_merge) > 1:
                cluster_list = list(cluster_ids_to_merge)
                main_cluster = cluster_list[0]
                for other_cluster in cluster_list[1:]:
                    if other_cluster in clusters:
                        main_cluster = merge_clusters(main_cluster, other_cluster)

        # Filter to clusters with multiple items
        multi_item_clusters = [
            group for group in clusters.values()
            if group.item_count > 1
        ]

        logger.info(f"Created {len(multi_item_clusters)} clusters from content")
        return multi_item_clusters

    def save_clusters(self, groups: list[ContentGroup]) -> int:
        """Save content clusters to the database.

        Args:
            groups: List of ContentGroup objects

        Returns:
            Number of clusters saved
        """
        saved = 0

        for group in groups:
            cluster = ContentCluster(
                primary_type=group.primary_type,
                primary_id=getattr(group.primary_item, "id", 0) or 0,
                title=self._get_title(group.primary_item),
                total_engagement=group.total_engagement,
                item_count=group.item_count,
                related_items=[
                    {"type": t, "id": getattr(item, "id", 0)}
                    for t, item in group.related_items
                ],
            )
            self.db.create_cluster(cluster)
            saved += 1

        return saved

    def _normalize_arxiv_id(self, arxiv_id: str) -> str:
        """Normalize an Arxiv ID."""
        match = re.match(r"(\d{4}\.\d{4,5})", arxiv_id)
        if match:
            return match.group(1)
        return arxiv_id

    def _normalize_url(self, url: str) -> str:
        """Normalize a URL for matching."""
        url = re.sub(r"^https?://", "", url)
        url = re.sub(r"^www\.", "", url)
        url = url.rstrip("/")
        return url.lower()

    def _extract_arxiv_ids(self, text: str) -> list[str]:
        """Extract Arxiv IDs from text."""
        pattern = r"(\d{4}\.\d{4,5})"
        matches = re.findall(pattern, text)
        return list(set(matches))

    def _get_engagement(self, item: ContentItem) -> int:
        """Get engagement metric for an item."""
        if isinstance(item, Tweet):
            return item.likes + item.retweets * 2 + item.quotes * 3
        elif isinstance(item, Paper):
            return item.citation_count
        elif isinstance(item, GitHubRelease):
            return item.stars
        return 0

    def _get_title(self, item: ContentItem) -> str:
        """Get title for an item."""
        if isinstance(item, Paper):
            return item.title
        elif isinstance(item, Tweet):
            return item.content[:100] + "..." if len(item.content) > 100 else item.content
        elif isinstance(item, BlogPost):
            return item.title
        elif isinstance(item, RSSItem):
            return item.title
        elif isinstance(item, GitHubRelease):
            return f"{item.repo_owner}/{item.repo_name} {item.release_tag}"
        return "Unknown"


def cluster_by_topic(
    items: list[ContentItem],
    topic_keywords: list[str],
) -> dict[str, list[ContentItem]]:
    """Cluster content items by topic keywords.

    Args:
        items: List of content items
        topic_keywords: List of topic keywords to match

    Returns:
        Dict mapping topic to list of items
    """
    topic_clusters: dict[str, list[ContentItem]] = defaultdict(list)

    for item in items:
        text = _get_item_text(item).lower()

        for keyword in topic_keywords:
            if keyword.lower() in text:
                topic_clusters[keyword].append(item)

    return dict(topic_clusters)


def _get_item_text(item: ContentItem) -> str:
    """Get searchable text from an item."""
    if isinstance(item, Paper):
        return f"{item.title} {item.abstract or ''}"
    elif isinstance(item, Tweet):
        return item.content
    elif isinstance(item, BlogPost):
        return f"{item.title} {item.content or ''}"
    elif isinstance(item, RSSItem):
        return f"{item.title} {item.description or ''}"
    elif isinstance(item, GitHubRelease):
        return f"{item.release_name or ''} {item.body or ''}"
    return ""
