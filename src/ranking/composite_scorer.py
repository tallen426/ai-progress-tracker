"""Composite researcher influence scorer."""

import asyncio
import logging
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from ..config import INSTITUTION_SCORES, RIS_WEIGHTS, get_settings
from ..storage.database import Database
from ..storage.models import Researcher
from .citation_analyzer import CitationAnalyzer
from .pagerank import PageRankCalculator

logger = logging.getLogger(__name__)


@dataclass
class ResearcherInfluenceScore:
    """Detailed breakdown of a researcher's influence score."""

    researcher_id: int
    researcher_name: str
    total_score: float

    # Component scores (normalized 0-1)
    citation_score: float
    social_score: float
    recency_score: float
    institution_score: float
    activity_score: float

    # Raw metrics
    h_index: int | None
    citation_count: int | None
    pagerank: float
    recent_papers: int
    recent_tweets: int

    calculated_at: datetime


class CompositeScorer:
    """Calculator for Researcher Influence Score (RIS)."""

    def __init__(
        self,
        db: Database,
        weights: dict[str, float] | None = None,
    ):
        """Initialize the composite scorer.

        Args:
            db: Database instance
            weights: Custom weights for score components (default from config)
        """
        self.db = db
        self.weights = weights or RIS_WEIGHTS
        self.citation_analyzer = CitationAnalyzer()
        self.pagerank = PageRankCalculator(db)

    async def calculate_all_scores(self) -> list[ResearcherInfluenceScore]:
        """Calculate RIS for all researchers in the database.

        Returns:
            List of ResearcherInfluenceScore objects
        """
        researchers = self.db.get_all_researchers()
        scores = []

        # First, update PageRank scores
        logger.info("Calculating PageRank scores...")
        self.pagerank.update_researcher_scores()

        # Reload researchers with updated pagerank
        researchers = self.db.get_all_researchers()

        logger.info(f"Calculating RIS for {len(researchers)} researchers...")

        for researcher in researchers:
            try:
                score = await self._calculate_researcher_score(researcher)
                scores.append(score)

                # Update researcher in DB
                researcher.ris_score = score.total_score
                researcher.h_index = score.h_index
                researcher.citation_count = score.citation_count
                researcher.pagerank_score = score.pagerank
                researcher.activity_score = score.activity_score
                researcher.last_updated = datetime.utcnow()
                self.db.upsert_researcher(researcher)

            except Exception as e:
                logger.error(f"Error calculating score for {researcher.name}: {e}")
                continue

        # Sort by total score
        scores.sort(key=lambda x: x.total_score, reverse=True)

        logger.info(f"Calculated RIS for {len(scores)} researchers")
        return scores

    async def _calculate_researcher_score(
        self,
        researcher: Researcher,
    ) -> ResearcherInfluenceScore:
        """Calculate RIS for a single researcher.

        Args:
            researcher: Researcher object

        Returns:
            ResearcherInfluenceScore object
        """
        # Citation score
        citation_score = 0.0
        h_index = None
        citation_count = None

        if researcher.semantic_scholar_id:
            try:
                citation_score = await self.citation_analyzer.calculate_citation_score(
                    researcher
                )
                metrics = await self.citation_analyzer.get_author_metrics(
                    researcher.semantic_scholar_id
                )
                h_index = metrics.get("h_index")
                citation_count = metrics.get("citation_count")
            except Exception as e:
                logger.debug(f"Error getting citations for {researcher.name}: {e}")

        # Social score (PageRank)
        social_score = researcher.pagerank_score or 0.0

        # Institution score
        institution_score = self._calculate_institution_score(researcher)

        # Activity score (recent publishing/tweeting)
        activity_score, recent_papers, recent_tweets = await self._calculate_activity_score(
            researcher
        )

        # Recency score (how recent is their impactful work)
        recency_score = await self._calculate_recency_score(researcher)

        # Calculate weighted total
        total_score = (
            self.weights["citation"] * citation_score
            + self.weights["social"] * social_score
            + self.weights["recency"] * recency_score
            + self.weights["institution"] * institution_score
            + self.weights["activity"] * activity_score
        )

        return ResearcherInfluenceScore(
            researcher_id=researcher.id or 0,
            researcher_name=researcher.name,
            total_score=total_score,
            citation_score=citation_score,
            social_score=social_score,
            recency_score=recency_score,
            institution_score=institution_score,
            activity_score=activity_score,
            h_index=h_index,
            citation_count=citation_count,
            pagerank=researcher.pagerank_score or 0.0,
            recent_papers=recent_papers,
            recent_tweets=recent_tweets,
            calculated_at=datetime.utcnow(),
        )

    def _calculate_institution_score(self, researcher: Researcher) -> float:
        """Calculate institution-based score.

        Args:
            researcher: Researcher object

        Returns:
            Normalized institution score (0-1)
        """
        # Check institution field
        if researcher.institution:
            institution_lower = researcher.institution.lower()
            for inst_key, score in INSTITUTION_SCORES.items():
                if inst_key in institution_lower:
                    return score

        # Check category (from seed data)
        if researcher.category:
            category_lower = researcher.category.lower()
            for inst_key, score in INSTITUTION_SCORES.items():
                if inst_key in category_lower:
                    return score

        return 0.0

    async def _calculate_activity_score(
        self,
        researcher: Researcher,
    ) -> tuple[float, int, int]:
        """Calculate activity score based on recent output.

        Args:
            researcher: Researcher object

        Returns:
            Tuple of (activity_score, recent_papers, recent_tweets)
        """
        recent_papers = 0
        recent_tweets = 0

        # Count recent papers (from Semantic Scholar)
        if researcher.semantic_scholar_id:
            try:
                papers = await self.citation_analyzer.get_author_papers(
                    researcher.semantic_scholar_id, limit=50
                )
                current_year = datetime.utcnow().year
                recent_papers = sum(
                    1 for p in papers
                    if p.get("year") and p["year"] >= current_year - 1
                )
            except Exception:
                pass

        # Count recent tweets (from our database)
        if researcher.twitter_handle:
            tweets = self.db.get_recent_tweets(hours=168)  # 7 days
            recent_tweets = sum(
                1 for t in tweets
                if t.author_handle and t.author_handle.lower() == researcher.twitter_handle.lower()
            )

        # Normalize: ~10 papers/year and ~10 tweets/week is active
        paper_score = min(recent_papers / 10.0, 1.0)
        tweet_score = min(recent_tweets / 10.0, 1.0)

        activity_score = 0.6 * paper_score + 0.4 * tweet_score

        return activity_score, recent_papers, recent_tweets

    async def _calculate_recency_score(self, researcher: Researcher) -> float:
        """Calculate recency score based on recent high-impact work.

        Args:
            researcher: Researcher object

        Returns:
            Normalized recency score (0-1)
        """
        if not researcher.semantic_scholar_id:
            return 0.0

        try:
            papers = await self.citation_analyzer.get_author_papers(
                researcher.semantic_scholar_id, limit=50
            )
        except Exception:
            return 0.0

        current_year = datetime.utcnow().year

        # Calculate recency-weighted impact
        weighted_citations = 0.0
        total_weight = 0.0

        for paper in papers:
            year = paper.get("year")
            citations = paper.get("citationCount", 0)

            if year is None:
                continue

            # Weight by recency (exponential decay)
            years_ago = current_year - year
            if years_ago < 0:
                years_ago = 0

            weight = 0.5 ** (years_ago / 2)  # Half-life of 2 years
            weighted_citations += citations * weight
            total_weight += weight

        if total_weight == 0:
            return 0.0

        avg_weighted_citations = weighted_citations / total_weight

        # Normalize (100+ recent weighted citations is excellent)
        return min(avg_weighted_citations / 100.0, 1.0)

    def get_top_researchers(self, limit: int = 20) -> list[Researcher]:
        """Get top researchers by RIS score.

        Args:
            limit: Maximum researchers to return

        Returns:
            List of Researcher objects
        """
        researchers = self.db.get_all_researchers()
        researchers.sort(key=lambda r: r.ris_score or 0, reverse=True)
        return researchers[:limit]

    def get_score_breakdown(self, researcher_id: int) -> dict[str, Any] | None:
        """Get detailed score breakdown for a researcher.

        Args:
            researcher_id: ID of the researcher

        Returns:
            Dict with score breakdown or None
        """
        researchers = self.db.get_all_researchers()
        researcher = next((r for r in researchers if r.id == researcher_id), None)

        if not researcher:
            return None

        return {
            "researcher_id": researcher.id,
            "name": researcher.name,
            "total_ris": researcher.ris_score,
            "components": {
                "citation": {
                    "weight": self.weights["citation"],
                    "h_index": researcher.h_index,
                    "citation_count": researcher.citation_count,
                },
                "social": {
                    "weight": self.weights["social"],
                    "pagerank": researcher.pagerank_score,
                },
                "institution": {
                    "weight": self.weights["institution"],
                    "institution": researcher.institution,
                    "category": researcher.category,
                },
                "activity": {
                    "weight": self.weights["activity"],
                    "score": researcher.activity_score,
                },
                "recency": {
                    "weight": self.weights["recency"],
                },
            },
            "last_updated": researcher.last_updated,
        }

    async def close(self) -> None:
        """Close resources."""
        await self.citation_analyzer.close()
