"""Database models for AI Progress Tracker."""

import json
from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, Field


class Researcher(BaseModel):
    """A researcher in the AI field."""

    id: Optional[int] = None
    name: str
    twitter_handle: Optional[str] = None
    semantic_scholar_id: Optional[str] = None
    institution: Optional[str] = None
    category: Optional[str] = None  # e.g., "anthropic", "openai", "academia"

    # Scoring components
    ris_score: float = 0.0
    h_index: Optional[int] = None
    citation_count: Optional[int] = None
    pagerank_score: float = 0.0
    activity_score: float = 0.0

    last_updated: Optional[datetime] = None
    created_at: datetime = Field(default_factory=datetime.utcnow)


class Paper(BaseModel):
    """An academic paper from Arxiv or other sources."""

    id: Optional[int] = None
    arxiv_id: Optional[str] = None
    doi: Optional[str] = None
    title: str
    abstract: Optional[str] = None
    authors: list[str] = Field(default_factory=list)
    categories: list[str] = Field(default_factory=list)
    published_date: Optional[datetime] = None
    updated_date: Optional[datetime] = None
    pdf_url: Optional[str] = None
    source_url: Optional[str] = None

    # Computed fields
    relevance_score: float = 0.0
    summary: Optional[str] = None
    key_claims: Optional[str] = None

    # Metadata
    citation_count: int = 0
    created_at: datetime = Field(default_factory=datetime.utcnow)


class Tweet(BaseModel):
    """A tweet from Twitter/X."""

    id: Optional[int] = None
    tweet_id: str
    author_id: Optional[str] = None
    author_handle: Optional[str] = None
    author_name: Optional[str] = None
    content: str
    likes: int = 0
    retweets: int = 0
    replies: int = 0
    quotes: int = 0
    urls: list[str] = Field(default_factory=list)
    hashtags: list[str] = Field(default_factory=list)
    mentioned_users: list[str] = Field(default_factory=list)
    referenced_papers: list[str] = Field(default_factory=list)  # Arxiv IDs

    # Computed fields
    relevance_score: float = 0.0

    # Timestamps
    tweet_created_at: Optional[datetime] = None
    created_at: datetime = Field(default_factory=datetime.utcnow)


class FollowRelation(BaseModel):
    """A follow relationship between two researchers."""

    follower_id: int
    followed_id: int
    follower_handle: Optional[str] = None
    followed_handle: Optional[str] = None
    discovered_at: datetime = Field(default_factory=datetime.utcnow)


class BlogPost(BaseModel):
    """A blog post from a lab or researcher."""

    id: Optional[int] = None
    source: str  # e.g., "openai", "anthropic", "deepmind"
    url: str
    title: str
    content: Optional[str] = None
    summary: Optional[str] = None
    authors: list[str] = Field(default_factory=list)
    published_date: Optional[datetime] = None

    # Computed fields
    relevance_score: float = 0.0

    created_at: datetime = Field(default_factory=datetime.utcnow)


class GitHubRelease(BaseModel):
    """A GitHub repository release."""

    id: Optional[int] = None
    repo_owner: str
    repo_name: str
    release_tag: str
    release_name: Optional[str] = None
    body: Optional[str] = None
    html_url: str
    published_at: Optional[datetime] = None
    is_prerelease: bool = False

    # Metadata
    stars: int = 0
    forks: int = 0

    created_at: datetime = Field(default_factory=datetime.utcnow)


class RSSItem(BaseModel):
    """An item from an RSS feed."""

    id: Optional[int] = None
    feed_name: str
    feed_url: str
    item_url: str
    title: str
    description: Optional[str] = None
    summary: Optional[str] = None
    authors: list[str] = Field(default_factory=list)
    published_date: Optional[datetime] = None

    # Computed fields
    relevance_score: float = 0.0

    created_at: datetime = Field(default_factory=datetime.utcnow)


class ContentCluster(BaseModel):
    """A cluster of related content items."""

    id: Optional[int] = None
    primary_type: str  # "paper", "tweet", "blog", etc.
    primary_id: int
    title: Optional[str] = None
    total_engagement: int = 0
    item_count: int = 1

    # Related items stored as JSON
    related_items: list[dict[str, Any]] = Field(default_factory=list)

    created_at: datetime = Field(default_factory=datetime.utcnow)


class ClusterItem(BaseModel):
    """An item within a content cluster."""

    cluster_id: int
    content_type: str
    content_id: int


class Digest(BaseModel):
    """A generated daily digest."""

    id: Optional[int] = None
    date: datetime
    highlights_summary: Optional[str] = None
    top_papers: list[dict[str, Any]] = Field(default_factory=list)
    notable_tweets: list[dict[str, Any]] = Field(default_factory=list)
    lab_updates: list[dict[str, Any]] = Field(default_factory=list)
    code_releases: list[dict[str, Any]] = Field(default_factory=list)
    stats: dict[str, Any] = Field(default_factory=dict)

    # Full content as JSON for storage
    content_json: Optional[str] = None

    generated_at: datetime = Field(default_factory=datetime.utcnow)

    def to_json(self) -> str:
        """Convert digest to JSON string."""
        return json.dumps(self.model_dump(mode="json"), indent=2, default=str)

    @classmethod
    def from_json(cls, json_str: str) -> "Digest":
        """Create digest from JSON string."""
        return cls.model_validate_json(json_str)


# Type alias for content items
ContentItem = Paper | Tweet | BlogPost | GitHubRelease | RSSItem
