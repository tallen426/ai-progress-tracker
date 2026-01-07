"""JSON digest generator for AI Progress Tracker."""

import json
import logging
from datetime import datetime
from typing import Any

from ..processing.summarizer import Summarizer
from ..storage.database import Database
from ..storage.models import Digest

logger = logging.getLogger(__name__)


class JSONDigestGenerator:
    """Generates JSON format digests."""

    def __init__(self, db: Database):
        """Initialize the digest generator.

        Args:
            db: Database instance
        """
        self.db = db
        self.summarizer = Summarizer()

    async def generate(
        self,
        days: int = 1,
        include_summaries: bool = True,
    ) -> dict[str, Any]:
        """Generate a digest in JSON format.

        Args:
            days: Number of days to include
            include_summaries: Whether to generate AI summaries

        Returns:
            Digest data as dict
        """
        # Collect content from database
        papers = self.db.get_recent_papers(days=days, limit=50)
        tweets = self.db.get_recent_tweets(hours=days * 24, limit=100)
        blogs = self.db.get_recent_blog_posts(days=days, limit=20)
        releases = self.db.get_recent_releases(days=days, limit=20)
        rss_items = self.db.get_recent_rss_items(days=days, limit=50)

        # Sort by relevance
        papers.sort(key=lambda x: x.relevance_score or 0, reverse=True)
        tweets.sort(key=lambda x: x.relevance_score or 0, reverse=True)

        # Generate highlights summary
        highlights_summary = ""
        if include_summaries and await self.summarizer.is_available():
            try:
                highlights_summary = await self.summarizer.generate_digest_summary(
                    papers[:5], tweets[:5], blogs[:3]
                )
            except Exception as e:
                logger.error(f"Error generating summary: {e}")
                highlights_summary = "Summary generation failed"

        # Build digest structure
        digest_data = {
            "date": datetime.utcnow().isoformat(),
            "highlights_summary": highlights_summary,
            "stats": {
                "papers_count": len(papers),
                "tweets_count": len(tweets),
                "blogs_count": len(blogs),
                "releases_count": len(releases),
                "rss_count": len(rss_items),
            },
            "top_papers": [
                self._paper_to_dict(p) for p in papers[:10]
            ],
            "papers_by_category": self._group_papers_by_category(papers),
            "notable_tweets": [
                self._tweet_to_dict(t) for t in tweets[:20]
            ],
            "lab_updates": [
                self._blog_to_dict(b) for b in blogs
            ],
            "code_releases": [
                self._release_to_dict(r) for r in releases
            ],
            "rss_highlights": [
                self._rss_to_dict(i) for i in rss_items[:10]
            ],
        }

        # Save to database
        digest = Digest(
            date=datetime.utcnow(),
            highlights_summary=highlights_summary,
            top_papers=[self._paper_to_dict(p) for p in papers[:10]],
            notable_tweets=[self._tweet_to_dict(t) for t in tweets[:10]],
            lab_updates=[self._blog_to_dict(b) for b in blogs],
            code_releases=[self._release_to_dict(r) for r in releases],
            stats=digest_data["stats"],
            content_json=json.dumps(digest_data, default=str),
        )
        self.db.save_digest(digest)

        return digest_data

    def _paper_to_dict(self, paper) -> dict[str, Any]:
        """Convert Paper to dict."""
        return {
            "arxiv_id": paper.arxiv_id,
            "title": paper.title,
            "authors": paper.authors,
            "abstract": paper.abstract[:500] + "..." if paper.abstract and len(paper.abstract) > 500 else paper.abstract,
            "categories": paper.categories,
            "published_date": paper.published_date.isoformat() if paper.published_date else None,
            "pdf_url": paper.pdf_url,
            "source_url": paper.source_url,
            "relevance_score": paper.relevance_score,
            "summary": paper.summary,
            "citation_count": paper.citation_count,
        }

    def _tweet_to_dict(self, tweet) -> dict[str, Any]:
        """Convert Tweet to dict."""
        return {
            "tweet_id": tweet.tweet_id,
            "author_handle": tweet.author_handle,
            "author_name": tweet.author_name,
            "content": tweet.content,
            "likes": tweet.likes,
            "retweets": tweet.retweets,
            "quotes": tweet.quotes,
            "urls": tweet.urls,
            "referenced_papers": tweet.referenced_papers,
            "created_at": tweet.tweet_created_at.isoformat() if tweet.tweet_created_at else None,
            "relevance_score": tweet.relevance_score,
        }

    def _blog_to_dict(self, blog) -> dict[str, Any]:
        """Convert BlogPost to dict."""
        return {
            "source": blog.source,
            "title": blog.title,
            "url": blog.url,
            "summary": blog.summary or blog.content[:300] if blog.content else None,
            "published_date": blog.published_date.isoformat() if blog.published_date else None,
            "relevance_score": blog.relevance_score,
        }

    def _release_to_dict(self, release) -> dict[str, Any]:
        """Convert GitHubRelease to dict."""
        return {
            "repo": f"{release.repo_owner}/{release.repo_name}",
            "tag": release.release_tag,
            "name": release.release_name,
            "url": release.html_url,
            "body": release.body[:500] + "..." if release.body and len(release.body) > 500 else release.body,
            "published_at": release.published_at.isoformat() if release.published_at else None,
            "stars": release.stars,
            "is_prerelease": release.is_prerelease,
        }

    def _rss_to_dict(self, item) -> dict[str, Any]:
        """Convert RSSItem to dict."""
        return {
            "feed_name": item.feed_name,
            "title": item.title,
            "url": item.item_url,
            "description": item.description[:300] + "..." if item.description and len(item.description) > 300 else item.description,
            "published_date": item.published_date.isoformat() if item.published_date else None,
            "relevance_score": item.relevance_score,
        }

    def _group_papers_by_category(self, papers) -> dict[str, list[dict]]:
        """Group papers by Arxiv category."""
        categories = {
            "cs.LG": "Machine Learning",
            "cs.CL": "NLP & Language",
            "cs.CV": "Computer Vision",
            "cs.AI": "Artificial Intelligence",
            "stat.ML": "Statistical ML",
            "cs.NE": "Neural Computing",
        }

        grouped = {name: [] for name in categories.values()}
        grouped["Other"] = []

        for paper in papers:
            added = False
            for cat_code, cat_name in categories.items():
                if cat_code in paper.categories:
                    grouped[cat_name].append({
                        "title": paper.title,
                        "arxiv_id": paper.arxiv_id,
                        "relevance_score": paper.relevance_score,
                    })
                    added = True
                    break
            if not added:
                grouped["Other"].append({
                    "title": paper.title,
                    "arxiv_id": paper.arxiv_id,
                    "relevance_score": paper.relevance_score,
                })

        # Remove empty categories
        return {k: v for k, v in grouped.items() if v}

    async def generate_markdown(self, days: int = 1) -> str:
        """Generate a markdown format digest.

        Args:
            days: Number of days to include

        Returns:
            Digest as markdown string
        """
        data = await self.generate(days=days, include_summaries=True)

        md_parts = [
            f"# AI Progress Digest - {datetime.now().strftime('%Y-%m-%d')}",
            "",
            "## Highlights",
            data.get("highlights_summary", "No summary available"),
            "",
        ]

        # Top papers
        if data.get("top_papers"):
            md_parts.append("## Top Papers")
            for i, paper in enumerate(data["top_papers"][:5], 1):
                md_parts.append(f"\n### {i}. {paper['title']}")
                md_parts.append(f"**Authors:** {', '.join(paper['authors'][:3])}")
                if paper.get("abstract"):
                    md_parts.append(f"\n{paper['abstract'][:300]}...")
                if paper.get("pdf_url"):
                    md_parts.append(f"\n[PDF]({paper['pdf_url']})")
                md_parts.append("")

        # Notable tweets
        if data.get("notable_tweets"):
            md_parts.append("## Notable Tweets")
            for tweet in data["notable_tweets"][:10]:
                md_parts.append(f"\n**@{tweet['author_handle']}**: {tweet['content'][:200]}")
                md_parts.append(f"*{tweet['likes']} likes, {tweet['retweets']} RTs*")
            md_parts.append("")

        # Lab updates
        if data.get("lab_updates"):
            md_parts.append("## Lab Updates")
            for blog in data["lab_updates"]:
                md_parts.append(f"\n- **[{blog['source']}]** [{blog['title']}]({blog['url']})")
            md_parts.append("")

        # Code releases
        if data.get("code_releases"):
            md_parts.append("## Code Releases")
            for release in data["code_releases"][:5]:
                md_parts.append(f"\n- **{release['repo']}** {release['tag']} - {release['name'] or 'New release'}")
            md_parts.append("")

        # Stats
        stats = data.get("stats", {})
        md_parts.append("## Stats")
        md_parts.append(f"- Papers tracked: {stats.get('papers_count', 0)}")
        md_parts.append(f"- Tweets analyzed: {stats.get('tweets_count', 0)}")
        md_parts.append(f"- Blog posts: {stats.get('blogs_count', 0)}")
        md_parts.append(f"- Code releases: {stats.get('releases_count', 0)}")

        return "\n".join(md_parts)

    async def close(self) -> None:
        """Close resources."""
        await self.summarizer.close()
