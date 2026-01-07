"""Content relevance scoring for AI Progress Tracker."""

import logging
import math
import re
from datetime import datetime, timedelta
from typing import Any

from ..config import RELEVANCE_WEIGHTS, get_settings
from ..storage.database import Database
from ..storage.models import (
    BlogPost,
    ContentItem,
    GitHubRelease,
    Paper,
    Researcher,
    RSSItem,
    Tweet,
)

logger = logging.getLogger(__name__)


class RelevanceScorer:
    """Scores content items by relevance."""

    def __init__(
        self,
        db: Database,
        topic_keywords: list[str] | None = None,
        weights: dict[str, float] | None = None,
    ):
        """Initialize the relevance scorer.

        Args:
            db: Database instance
            topic_keywords: Keywords for topic relevance scoring
            weights: Custom weights for relevance components
        """
        self.db = db
        self.weights = weights or RELEVANCE_WEIGHTS
        self.topic_keywords = topic_keywords or self._default_keywords()
        self._researcher_cache: dict[str, Researcher] | None = None

    def _default_keywords(self) -> list[str]:
        """Get default AI/ML topic keywords."""
        return [
            "large language model", "llm", "transformer", "attention",
            "diffusion model", "generative ai", "gpt", "claude",
            "reinforcement learning", "rlhf", "dpo", "ppo",
            "chain of thought", "reasoning", "in-context learning",
            "multimodal", "vision language", "vlm",
            "alignment", "safety", "jailbreak", "red team",
            "interpretability", "mechanistic interpretability",
            "scaling laws", "emergent", "capabilities",
            "instruction tuning", "fine-tuning", "lora", "qlora",
            "agents", "tool use", "function calling",
            "rag", "retrieval augmented", "embeddings",
            "quantization", "distillation", "pruning",
            "synthetic data", "data augmentation",
            "benchmark", "evaluation", "leaderboard",
            "neural network", "deep learning", "machine learning",
        ]

    def _get_researcher_cache(self) -> dict[str, Researcher]:
        """Get cached researcher lookup by twitter handle."""
        if self._researcher_cache is None:
            researchers = self.db.get_all_researchers()
            self._researcher_cache = {
                r.twitter_handle.lower(): r
                for r in researchers
                if r.twitter_handle
            }
        return self._researcher_cache

    def score_item(self, item: ContentItem) -> float:
        """Calculate relevance score for a content item.

        Args:
            item: Content item to score

        Returns:
            Relevance score (0-1)
        """
        scores = {
            "author_ris": self._score_author_ris(item),
            "engagement": self._score_engagement(item),
            "topic_relevance": self._score_topic_relevance(item),
            "novelty": self._score_novelty(item),
            "timeliness": self._score_timeliness(item),
        }

        # Weighted sum
        total = sum(
            scores[key] * self.weights.get(key, 0)
            for key in scores
        )

        return min(total, 1.0)

    def score_items(self, items: list[ContentItem]) -> list[tuple[ContentItem, float]]:
        """Score multiple content items.

        Args:
            items: List of content items

        Returns:
            List of (item, score) tuples sorted by score descending
        """
        scored = [(item, self.score_item(item)) for item in items]
        scored.sort(key=lambda x: x[1], reverse=True)
        return scored

    def _score_author_ris(self, item: ContentItem) -> float:
        """Score based on author's Researcher Influence Score.

        Args:
            item: Content item

        Returns:
            Normalized author RIS score (0-1)
        """
        cache = self._get_researcher_cache()

        if isinstance(item, Paper):
            # Check if any author is a tracked researcher
            max_ris = 0.0
            for author_name in item.authors:
                # Try to find researcher by name
                researchers = self.db.get_all_researchers()
                for r in researchers:
                    if self._name_matches(author_name, r.name):
                        max_ris = max(max_ris, r.ris_score or 0)
            return max_ris

        elif isinstance(item, Tweet):
            if item.author_handle:
                researcher = cache.get(item.author_handle.lower())
                if researcher:
                    return researcher.ris_score or 0
            return 0.0

        elif isinstance(item, BlogPost):
            # Lab blogs get high author score
            source_scores = {
                "openai": 0.9,
                "anthropic": 0.9,
                "deepmind": 0.9,
                "google": 0.8,
                "meta": 0.8,
            }
            return source_scores.get(item.source.lower(), 0.3)

        return 0.0

    def _score_engagement(self, item: ContentItem) -> float:
        """Score based on engagement metrics.

        Args:
            item: Content item

        Returns:
            Normalized engagement score (0-1)
        """
        if isinstance(item, Tweet):
            # Engagement formula: likes + 2*RTs + 3*quotes
            engagement = item.likes + item.retweets * 2 + item.quotes * 3
            # Log scale normalization (1000+ engagement is high)
            if engagement <= 0:
                return 0.0
            return min(math.log10(engagement + 1) / 3, 1.0)

        elif isinstance(item, Paper):
            # Citation count
            citations = item.citation_count
            if citations <= 0:
                return 0.0
            # Log scale (100+ citations is high for recent papers)
            return min(math.log10(citations + 1) / 2, 1.0)

        elif isinstance(item, GitHubRelease):
            # Stars
            stars = item.stars
            if stars <= 0:
                return 0.0
            # Log scale (10000+ stars is high)
            return min(math.log10(stars + 1) / 4, 1.0)

        return 0.0

    def _score_topic_relevance(self, item: ContentItem) -> float:
        """Score based on topic keyword matching.

        Args:
            item: Content item

        Returns:
            Normalized topic relevance score (0-1)
        """
        text = self._get_item_text(item).lower()

        if not text:
            return 0.0

        # Count matching keywords
        matches = 0
        for keyword in self.topic_keywords:
            if keyword.lower() in text:
                matches += 1

        # Normalize (matching 5+ keywords is highly relevant)
        return min(matches / 5, 1.0)

    def _score_novelty(self, item: ContentItem) -> float:
        """Score based on content novelty.

        Higher score for content that seems novel/unique.

        Args:
            item: Content item

        Returns:
            Novelty score (0-1)
        """
        text = self._get_item_text(item).lower()

        if not text:
            return 0.5

        # Simple heuristics for novelty
        novelty_indicators = [
            "new", "novel", "first", "breakthrough", "state-of-the-art",
            "sota", "outperform", "surpass", "introduce", "propose",
            "we present", "we introduce", "we propose", "we develop",
        ]

        score = 0.5  # Base score

        for indicator in novelty_indicators:
            if indicator in text:
                score += 0.1

        return min(score, 1.0)

    def _score_timeliness(self, item: ContentItem) -> float:
        """Score based on recency.

        Args:
            item: Content item

        Returns:
            Timeliness score (0-1)
        """
        timestamp = self._get_item_timestamp(item)

        if timestamp is None:
            return 0.5

        now = datetime.utcnow()
        age = now - timestamp

        # Decay function: 1.0 for today, 0.5 at 3 days, ~0.25 at 7 days
        if age < timedelta(hours=24):
            return 1.0
        elif age < timedelta(days=3):
            return 0.8
        elif age < timedelta(days=7):
            return 0.5
        elif age < timedelta(days=14):
            return 0.3
        else:
            return 0.1

    def _get_item_text(self, item: ContentItem) -> str:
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

    def _get_item_timestamp(self, item: ContentItem) -> datetime | None:
        """Get timestamp from an item."""
        if isinstance(item, Paper):
            return item.published_date
        elif isinstance(item, Tweet):
            return item.tweet_created_at
        elif isinstance(item, BlogPost):
            return item.published_date
        elif isinstance(item, RSSItem):
            return item.published_date
        elif isinstance(item, GitHubRelease):
            return item.published_at
        return None

    def _name_matches(self, name1: str, name2: str) -> bool:
        """Check if two names likely refer to the same person.

        Args:
            name1: First name
            name2: Second name

        Returns:
            True if names match
        """
        # Normalize names
        n1 = name1.lower().strip()
        n2 = name2.lower().strip()

        if n1 == n2:
            return True

        # Check if one contains the other
        if n1 in n2 or n2 in n1:
            return True

        # Check last name match
        parts1 = n1.split()
        parts2 = n2.split()

        if parts1 and parts2:
            if parts1[-1] == parts2[-1]:
                # Same last name, check first initial
                if parts1[0][0] == parts2[0][0]:
                    return True

        return False

    def update_item_scores(
        self,
        papers: list[Paper],
        tweets: list[Tweet],
        blogs: list[BlogPost],
        rss_items: list[RSSItem],
    ) -> int:
        """Update relevance scores for items and save to database.

        Args:
            papers: List of papers
            tweets: List of tweets
            blogs: List of blog posts
            rss_items: List of RSS items

        Returns:
            Number of items updated
        """
        updated = 0

        for paper in papers:
            paper.relevance_score = self.score_item(paper)
            self.db.upsert_paper(paper)
            updated += 1

        for tweet in tweets:
            tweet.relevance_score = self.score_item(tweet)
            self.db.upsert_tweet(tweet)
            updated += 1

        for blog in blogs:
            blog.relevance_score = self.score_item(blog)
            self.db.upsert_blog_post(blog)
            updated += 1

        for item in rss_items:
            item.relevance_score = self.score_item(item)
            self.db.upsert_rss_item(item)
            updated += 1

        logger.info(f"Updated relevance scores for {updated} items")
        return updated
