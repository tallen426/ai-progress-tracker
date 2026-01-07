"""Main orchestration module for AI Progress Tracker."""

import asyncio
import logging
from datetime import datetime
from typing import Any

from .collectors import (
    ArxivCollector,
    GitHubCollector,
    LabBlogCollector,
    RSSCollector,
    TwitterCollector,
)
from .config import get_settings
from .delivery.json_output import JSONDigestGenerator
from .processing.clustering import ContentClusterer
from .processing.deduplication import Deduplicator
from .processing.relevance import RelevanceScorer
from .processing.summarizer import Summarizer
from .ranking import CompositeScorer, SocialGraphBuilder
from .storage.database import Database, get_database
from .storage.models import Paper, Tweet

logger = logging.getLogger(__name__)


class AIProgressTracker:
    """Main orchestrator for the AI Progress Tracker pipeline."""

    def __init__(self, db: Database | None = None):
        """Initialize the tracker.

        Args:
            db: Database instance (default: global instance)
        """
        self.db = db or get_database()
        self.settings = get_settings()

        # Initialize collectors
        self.arxiv = ArxivCollector()
        self.twitter = TwitterCollector()
        self.github = GitHubCollector()
        self.rss = RSSCollector()
        self.lab_blogs = LabBlogCollector()

        # Initialize processors
        self.deduplicator = Deduplicator()
        self.clusterer = ContentClusterer(self.db)
        self.relevance_scorer = RelevanceScorer(self.db)
        self.summarizer = Summarizer()

        # Initialize rankers
        self.scorer = CompositeScorer(self.db)
        self.social_graph = SocialGraphBuilder(self.db)

    async def run_daily_pipeline(
        self,
        collect: bool = True,
        score: bool = True,
        summarize: bool = True,
    ) -> dict[str, Any]:
        """Run the complete daily pipeline.

        Args:
            collect: Whether to collect new content
            score: Whether to update relevance scores
            summarize: Whether to generate summaries

        Returns:
            Pipeline results dict
        """
        results = {
            "started_at": datetime.utcnow().isoformat(),
            "collection": {},
            "processing": {},
            "output": {},
        }

        try:
            # Step 1: Collect content
            if collect:
                logger.info("Starting content collection...")
                results["collection"] = await self._collect_all()

            # Step 2: Process and score
            if score:
                logger.info("Processing and scoring content...")
                results["processing"] = await self._process_content()

            # Step 3: Generate digest
            logger.info("Generating digest...")
            results["output"] = await self._generate_output(summarize)

            results["completed_at"] = datetime.utcnow().isoformat()
            results["status"] = "success"

        except Exception as e:
            logger.error(f"Pipeline error: {e}")
            results["error"] = str(e)
            results["status"] = "failed"

        return results

    async def _collect_all(self) -> dict[str, int]:
        """Collect content from all sources.

        Returns:
            Dict with counts per source
        """
        counts = {
            "papers": 0,
            "tweets": 0,
            "blogs": 0,
            "releases": 0,
            "rss": 0,
        }

        # Collect papers from Arxiv
        try:
            papers = await self.arxiv.collect_with_retry(days_back=1)
            for paper in papers:
                self.db.upsert_paper(paper)
            counts["papers"] = len(papers)
            logger.info(f"Collected {len(papers)} papers from Arxiv")
        except Exception as e:
            logger.error(f"Arxiv collection error: {e}")

        # Collect tweets
        if await self.twitter.is_available():
            try:
                researchers = self.db.get_all_researchers()
                handles = [r.twitter_handle for r in researchers if r.twitter_handle]

                if handles:
                    tweets = await self.twitter.collect(
                        usernames=handles[:50],  # Limit to avoid rate limits
                        hours_back=self.settings.content_lookback_hours,
                    )
                    for tweet in tweets:
                        self.db.upsert_tweet(tweet)
                    counts["tweets"] = len(tweets)
                    logger.info(f"Collected {len(tweets)} tweets")
            except Exception as e:
                logger.error(f"Twitter collection error: {e}")

        # Collect RSS feeds
        try:
            items = await self.rss.collect(days_back=1)
            for item in items:
                self.db.upsert_rss_item(item)
            counts["rss"] = len(items)
            logger.info(f"Collected {len(items)} RSS items")
        except Exception as e:
            logger.error(f"RSS collection error: {e}")

        # Collect lab blogs
        try:
            posts = await self.lab_blogs.collect(days_back=7)
            for post in posts:
                self.db.upsert_blog_post(post)
            counts["blogs"] = len(posts)
            logger.info(f"Collected {len(posts)} blog posts")
        except Exception as e:
            logger.error(f"Blog collection error: {e}")

        # Collect GitHub releases
        try:
            releases = await self.github.collect(days_back=7)
            for release in releases:
                self.db.upsert_github_release(release)
            counts["releases"] = len(releases)
            logger.info(f"Collected {len(releases)} GitHub releases")
        except Exception as e:
            logger.error(f"GitHub collection error: {e}")

        return counts

    async def _process_content(self) -> dict[str, Any]:
        """Process collected content.

        Returns:
            Processing results dict
        """
        results = {}

        # Get recent content
        papers = self.db.get_recent_papers(days=1, limit=200)
        tweets = self.db.get_recent_tweets(hours=24, limit=500)
        blogs = self.db.get_recent_blog_posts(days=7, limit=50)
        rss_items = self.db.get_recent_rss_items(days=7, limit=100)

        # Deduplicate
        self.deduplicator.reset()
        papers = self.deduplicator.deduplicate_list(papers)
        results["deduplicated_papers"] = len(papers)

        # Score relevance
        updated = self.relevance_scorer.update_item_scores(
            papers, tweets, blogs, rss_items
        )
        results["scored_items"] = updated

        # Cluster related content
        releases = self.db.get_recent_releases(days=7, limit=50)
        clusters = self.clusterer.cluster_content(
            papers, tweets, blogs, rss_items, releases
        )
        saved = self.clusterer.save_clusters(clusters)
        results["clusters_created"] = saved

        return results

    async def _generate_output(self, include_summaries: bool) -> dict[str, Any]:
        """Generate output digest.

        Args:
            include_summaries: Whether to include AI summaries

        Returns:
            Output generation results
        """
        generator = JSONDigestGenerator(self.db)

        try:
            digest = await generator.generate(
                days=1,
                include_summaries=include_summaries,
            )

            return {
                "digest_generated": True,
                "papers_included": len(digest.get("top_papers", [])),
                "tweets_included": len(digest.get("notable_tweets", [])),
            }
        finally:
            await generator.close()

    async def update_rankings(self) -> dict[str, Any]:
        """Update researcher rankings.

        Returns:
            Ranking update results
        """
        results = {}

        # Update social graph (if Twitter available)
        if await self.social_graph.is_available():
            try:
                edges = await self.social_graph.build_graph()
                results["social_edges"] = edges
            except Exception as e:
                logger.error(f"Social graph error: {e}")
                results["social_error"] = str(e)

        # Calculate RIS scores
        try:
            scores = await self.scorer.calculate_all_scores()
            results["researchers_scored"] = len(scores)

            if scores:
                results["top_researcher"] = {
                    "name": scores[0].researcher_name,
                    "score": scores[0].total_score,
                }
        except Exception as e:
            logger.error(f"Scoring error: {e}")
            results["scoring_error"] = str(e)

        return results

    async def close(self) -> None:
        """Close all resources."""
        await self.rss.close()
        await self.lab_blogs.close()
        await self.github.close()
        await self.summarizer.close()
        await self.scorer.close()


async def run_daily_digest() -> dict[str, Any]:
    """Convenience function to run the daily digest pipeline.

    Returns:
        Pipeline results
    """
    tracker = AIProgressTracker()
    try:
        return await tracker.run_daily_pipeline()
    finally:
        await tracker.close()


async def run_full_update() -> dict[str, Any]:
    """Run full update including rankings.

    Returns:
        Update results
    """
    tracker = AIProgressTracker()
    try:
        results = {}

        # Run daily pipeline
        results["pipeline"] = await tracker.run_daily_pipeline()

        # Update rankings
        results["rankings"] = await tracker.update_rankings()

        return results
    finally:
        await tracker.close()


if __name__ == "__main__":
    import sys

    logging.basicConfig(level=logging.INFO)

    if len(sys.argv) > 1 and sys.argv[1] == "--full":
        results = asyncio.run(run_full_update())
    else:
        results = asyncio.run(run_daily_digest())

    print(f"Results: {results}")
