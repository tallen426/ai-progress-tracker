"""Database management for AI Progress Tracker."""

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Generator, Optional

from ..config import get_data_dir, get_settings
from .models import (
    BlogPost,
    ContentCluster,
    Digest,
    FollowRelation,
    GitHubRelease,
    Paper,
    Researcher,
    RSSItem,
    Tweet,
)

# SQL Schema
SCHEMA = """
-- Researchers table
CREATE TABLE IF NOT EXISTS researchers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    twitter_handle TEXT,
    semantic_scholar_id TEXT,
    institution TEXT,
    category TEXT,
    ris_score REAL DEFAULT 0,
    h_index INTEGER,
    citation_count INTEGER,
    pagerank_score REAL DEFAULT 0,
    activity_score REAL DEFAULT 0,
    last_updated TIMESTAMP,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(name, twitter_handle)
);

-- Papers table
CREATE TABLE IF NOT EXISTS papers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    arxiv_id TEXT UNIQUE,
    doi TEXT,
    title TEXT NOT NULL,
    abstract TEXT,
    authors TEXT,  -- JSON array
    categories TEXT,  -- JSON array
    published_date TIMESTAMP,
    updated_date TIMESTAMP,
    pdf_url TEXT,
    source_url TEXT,
    relevance_score REAL DEFAULT 0,
    summary TEXT,
    key_claims TEXT,
    citation_count INTEGER DEFAULT 0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Tweets table
CREATE TABLE IF NOT EXISTS tweets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tweet_id TEXT UNIQUE NOT NULL,
    author_id TEXT,
    author_handle TEXT,
    author_name TEXT,
    content TEXT,
    likes INTEGER DEFAULT 0,
    retweets INTEGER DEFAULT 0,
    replies INTEGER DEFAULT 0,
    quotes INTEGER DEFAULT 0,
    urls TEXT,  -- JSON array
    hashtags TEXT,  -- JSON array
    mentioned_users TEXT,  -- JSON array
    referenced_papers TEXT,  -- JSON array of arxiv IDs
    relevance_score REAL DEFAULT 0,
    tweet_created_at TIMESTAMP,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Follow graph table
CREATE TABLE IF NOT EXISTS follow_graph (
    follower_id INTEGER,
    followed_id INTEGER,
    follower_handle TEXT,
    followed_handle TEXT,
    discovered_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (follower_id, followed_id)
);

-- Blog posts table
CREATE TABLE IF NOT EXISTS blog_posts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source TEXT NOT NULL,
    url TEXT UNIQUE NOT NULL,
    title TEXT NOT NULL,
    content TEXT,
    summary TEXT,
    authors TEXT,  -- JSON array
    published_date TIMESTAMP,
    relevance_score REAL DEFAULT 0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- GitHub releases table
CREATE TABLE IF NOT EXISTS github_releases (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    repo_owner TEXT NOT NULL,
    repo_name TEXT NOT NULL,
    release_tag TEXT NOT NULL,
    release_name TEXT,
    body TEXT,
    html_url TEXT NOT NULL,
    published_at TIMESTAMP,
    is_prerelease INTEGER DEFAULT 0,
    stars INTEGER DEFAULT 0,
    forks INTEGER DEFAULT 0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(repo_owner, repo_name, release_tag)
);

-- RSS items table
CREATE TABLE IF NOT EXISTS rss_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    feed_name TEXT NOT NULL,
    feed_url TEXT NOT NULL,
    item_url TEXT UNIQUE NOT NULL,
    title TEXT NOT NULL,
    description TEXT,
    summary TEXT,
    authors TEXT,  -- JSON array
    published_date TIMESTAMP,
    relevance_score REAL DEFAULT 0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Content clusters table
CREATE TABLE IF NOT EXISTS content_clusters (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    primary_type TEXT NOT NULL,
    primary_id INTEGER NOT NULL,
    title TEXT,
    total_engagement INTEGER DEFAULT 0,
    item_count INTEGER DEFAULT 1,
    related_items TEXT,  -- JSON array
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Cluster items table (junction table)
CREATE TABLE IF NOT EXISTS cluster_items (
    cluster_id INTEGER,
    content_type TEXT NOT NULL,
    content_id INTEGER NOT NULL,
    PRIMARY KEY (cluster_id, content_type, content_id),
    FOREIGN KEY (cluster_id) REFERENCES content_clusters(id)
);

-- Digests table
CREATE TABLE IF NOT EXISTS digests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    date DATE UNIQUE NOT NULL,
    highlights_summary TEXT,
    content_json TEXT,
    generated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Indexes for common queries
CREATE INDEX IF NOT EXISTS idx_papers_arxiv_id ON papers(arxiv_id);
CREATE INDEX IF NOT EXISTS idx_papers_published ON papers(published_date);
CREATE INDEX IF NOT EXISTS idx_tweets_author ON tweets(author_handle);
CREATE INDEX IF NOT EXISTS idx_tweets_created ON tweets(tweet_created_at);
CREATE INDEX IF NOT EXISTS idx_researchers_twitter ON researchers(twitter_handle);
CREATE INDEX IF NOT EXISTS idx_researchers_ris ON researchers(ris_score DESC);
CREATE INDEX IF NOT EXISTS idx_follow_graph_follower ON follow_graph(follower_id);
CREATE INDEX IF NOT EXISTS idx_follow_graph_followed ON follow_graph(followed_id);
"""


class Database:
    """SQLite database manager for AI Progress Tracker."""

    def __init__(self, db_path: Optional[str] = None):
        """Initialize database connection."""
        if db_path is None:
            settings = get_settings()
            db_path = settings.database_path

        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _init_db(self) -> None:
        """Initialize database schema."""
        with self._get_connection() as conn:
            conn.executescript(SCHEMA)

    @contextmanager
    def _get_connection(self) -> Generator[sqlite3.Connection, None, None]:
        """Get a database connection with row factory."""
        conn = sqlite3.connect(
            self.db_path,
            detect_types=sqlite3.PARSE_DECLTYPES | sqlite3.PARSE_COLNAMES
        )
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    # =========================================================================
    # Researcher operations
    # =========================================================================

    def upsert_researcher(self, researcher: Researcher) -> int:
        """Insert or update a researcher."""
        with self._get_connection() as conn:
            cursor = conn.execute(
                """
                INSERT INTO researchers (
                    name, twitter_handle, semantic_scholar_id, institution, category,
                    ris_score, h_index, citation_count, pagerank_score, activity_score,
                    last_updated, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(name, twitter_handle) DO UPDATE SET
                    semantic_scholar_id = excluded.semantic_scholar_id,
                    institution = excluded.institution,
                    category = excluded.category,
                    ris_score = excluded.ris_score,
                    h_index = excluded.h_index,
                    citation_count = excluded.citation_count,
                    pagerank_score = excluded.pagerank_score,
                    activity_score = excluded.activity_score,
                    last_updated = excluded.last_updated
                """,
                (
                    researcher.name,
                    researcher.twitter_handle,
                    researcher.semantic_scholar_id,
                    researcher.institution,
                    researcher.category,
                    researcher.ris_score,
                    researcher.h_index,
                    researcher.citation_count,
                    researcher.pagerank_score,
                    researcher.activity_score,
                    researcher.last_updated or datetime.utcnow(),
                    researcher.created_at,
                ),
            )
            return cursor.lastrowid or 0

    def get_researcher_by_twitter(self, twitter_handle: str) -> Optional[Researcher]:
        """Get a researcher by Twitter handle."""
        with self._get_connection() as conn:
            row = conn.execute(
                "SELECT * FROM researchers WHERE twitter_handle = ?",
                (twitter_handle,),
            ).fetchone()
            if row:
                return self._row_to_researcher(row)
        return None

    def get_researcher_by_name(self, name: str) -> Optional[Researcher]:
        """Get a researcher by name."""
        with self._get_connection() as conn:
            row = conn.execute(
                "SELECT * FROM researchers WHERE name = ?",
                (name,),
            ).fetchone()
            if row:
                return self._row_to_researcher(row)
        return None

    def get_all_researchers(self) -> list[Researcher]:
        """Get all researchers ordered by RIS score."""
        with self._get_connection() as conn:
            rows = conn.execute(
                "SELECT * FROM researchers ORDER BY ris_score DESC"
            ).fetchall()
            return [self._row_to_researcher(row) for row in rows]

    def get_researchers_by_category(self, category: str) -> list[Researcher]:
        """Get researchers by category."""
        with self._get_connection() as conn:
            rows = conn.execute(
                "SELECT * FROM researchers WHERE category = ? ORDER BY ris_score DESC",
                (category,),
            ).fetchall()
            return [self._row_to_researcher(row) for row in rows]

    def _row_to_researcher(self, row: sqlite3.Row) -> Researcher:
        """Convert a database row to a Researcher object."""
        return Researcher(
            id=row["id"],
            name=row["name"],
            twitter_handle=row["twitter_handle"],
            semantic_scholar_id=row["semantic_scholar_id"],
            institution=row["institution"],
            category=row["category"],
            ris_score=row["ris_score"] or 0,
            h_index=row["h_index"],
            citation_count=row["citation_count"],
            pagerank_score=row["pagerank_score"] or 0,
            activity_score=row["activity_score"] or 0,
            last_updated=row["last_updated"],
            created_at=row["created_at"],
        )

    # =========================================================================
    # Paper operations
    # =========================================================================

    def upsert_paper(self, paper: Paper) -> int:
        """Insert or update a paper."""
        with self._get_connection() as conn:
            cursor = conn.execute(
                """
                INSERT INTO papers (
                    arxiv_id, doi, title, abstract, authors, categories,
                    published_date, updated_date, pdf_url, source_url,
                    relevance_score, summary, key_claims, citation_count, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(arxiv_id) DO UPDATE SET
                    title = excluded.title,
                    abstract = excluded.abstract,
                    authors = excluded.authors,
                    categories = excluded.categories,
                    updated_date = excluded.updated_date,
                    relevance_score = excluded.relevance_score,
                    summary = excluded.summary,
                    key_claims = excluded.key_claims,
                    citation_count = excluded.citation_count
                """,
                (
                    paper.arxiv_id,
                    paper.doi,
                    paper.title,
                    paper.abstract,
                    json.dumps(paper.authors),
                    json.dumps(paper.categories),
                    paper.published_date,
                    paper.updated_date,
                    paper.pdf_url,
                    paper.source_url,
                    paper.relevance_score,
                    paper.summary,
                    paper.key_claims,
                    paper.citation_count,
                    paper.created_at,
                ),
            )
            return cursor.lastrowid or 0

    def get_paper_by_arxiv_id(self, arxiv_id: str) -> Optional[Paper]:
        """Get a paper by Arxiv ID."""
        with self._get_connection() as conn:
            row = conn.execute(
                "SELECT * FROM papers WHERE arxiv_id = ?",
                (arxiv_id,),
            ).fetchone()
            if row:
                return self._row_to_paper(row)
        return None

    def get_recent_papers(self, days: int = 7, limit: int = 100) -> list[Paper]:
        """Get recent papers ordered by relevance score."""
        with self._get_connection() as conn:
            rows = conn.execute(
                """
                SELECT * FROM papers
                WHERE published_date >= datetime('now', ?)
                ORDER BY relevance_score DESC, published_date DESC
                LIMIT ?
                """,
                (f"-{days} days", limit),
            ).fetchall()
            return [self._row_to_paper(row) for row in rows]

    def _row_to_paper(self, row: sqlite3.Row) -> Paper:
        """Convert a database row to a Paper object."""
        return Paper(
            id=row["id"],
            arxiv_id=row["arxiv_id"],
            doi=row["doi"],
            title=row["title"],
            abstract=row["abstract"],
            authors=json.loads(row["authors"]) if row["authors"] else [],
            categories=json.loads(row["categories"]) if row["categories"] else [],
            published_date=row["published_date"],
            updated_date=row["updated_date"],
            pdf_url=row["pdf_url"],
            source_url=row["source_url"],
            relevance_score=row["relevance_score"] or 0,
            summary=row["summary"],
            key_claims=row["key_claims"],
            citation_count=row["citation_count"] or 0,
            created_at=row["created_at"],
        )

    # =========================================================================
    # Tweet operations
    # =========================================================================

    def upsert_tweet(self, tweet: Tweet) -> int:
        """Insert or update a tweet."""
        with self._get_connection() as conn:
            cursor = conn.execute(
                """
                INSERT INTO tweets (
                    tweet_id, author_id, author_handle, author_name, content,
                    likes, retweets, replies, quotes, urls, hashtags,
                    mentioned_users, referenced_papers, relevance_score,
                    tweet_created_at, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(tweet_id) DO UPDATE SET
                    likes = excluded.likes,
                    retweets = excluded.retweets,
                    replies = excluded.replies,
                    quotes = excluded.quotes,
                    relevance_score = excluded.relevance_score
                """,
                (
                    tweet.tweet_id,
                    tweet.author_id,
                    tweet.author_handle,
                    tweet.author_name,
                    tweet.content,
                    tweet.likes,
                    tweet.retweets,
                    tweet.replies,
                    tweet.quotes,
                    json.dumps(tweet.urls),
                    json.dumps(tweet.hashtags),
                    json.dumps(tweet.mentioned_users),
                    json.dumps(tweet.referenced_papers),
                    tweet.relevance_score,
                    tweet.tweet_created_at,
                    tweet.created_at,
                ),
            )
            return cursor.lastrowid or 0

    def get_recent_tweets(self, hours: int = 24, limit: int = 100) -> list[Tweet]:
        """Get recent tweets ordered by relevance score."""
        with self._get_connection() as conn:
            rows = conn.execute(
                """
                SELECT * FROM tweets
                WHERE tweet_created_at >= datetime('now', ?)
                ORDER BY relevance_score DESC, tweet_created_at DESC
                LIMIT ?
                """,
                (f"-{hours} hours", limit),
            ).fetchall()
            return [self._row_to_tweet(row) for row in rows]

    def _row_to_tweet(self, row: sqlite3.Row) -> Tweet:
        """Convert a database row to a Tweet object."""
        return Tweet(
            id=row["id"],
            tweet_id=row["tweet_id"],
            author_id=row["author_id"],
            author_handle=row["author_handle"],
            author_name=row["author_name"],
            content=row["content"],
            likes=row["likes"] or 0,
            retweets=row["retweets"] or 0,
            replies=row["replies"] or 0,
            quotes=row["quotes"] or 0,
            urls=json.loads(row["urls"]) if row["urls"] else [],
            hashtags=json.loads(row["hashtags"]) if row["hashtags"] else [],
            mentioned_users=json.loads(row["mentioned_users"]) if row["mentioned_users"] else [],
            referenced_papers=json.loads(row["referenced_papers"]) if row["referenced_papers"] else [],
            relevance_score=row["relevance_score"] or 0,
            tweet_created_at=row["tweet_created_at"],
            created_at=row["created_at"],
        )

    # =========================================================================
    # Follow graph operations
    # =========================================================================

    def add_follow_relation(self, relation: FollowRelation) -> None:
        """Add a follow relationship."""
        with self._get_connection() as conn:
            conn.execute(
                """
                INSERT OR IGNORE INTO follow_graph (
                    follower_id, followed_id, follower_handle, followed_handle, discovered_at
                ) VALUES (?, ?, ?, ?, ?)
                """,
                (
                    relation.follower_id,
                    relation.followed_id,
                    relation.follower_handle,
                    relation.followed_handle,
                    relation.discovered_at,
                ),
            )

    def get_follow_graph(self) -> list[tuple[int, int]]:
        """Get all follow relationships as (follower_id, followed_id) tuples."""
        with self._get_connection() as conn:
            rows = conn.execute(
                "SELECT follower_id, followed_id FROM follow_graph"
            ).fetchall()
            return [(row["follower_id"], row["followed_id"]) for row in rows]

    def get_followers(self, researcher_id: int) -> list[int]:
        """Get IDs of researchers who follow the given researcher."""
        with self._get_connection() as conn:
            rows = conn.execute(
                "SELECT follower_id FROM follow_graph WHERE followed_id = ?",
                (researcher_id,),
            ).fetchall()
            return [row["follower_id"] for row in rows]

    def get_following(self, researcher_id: int) -> list[int]:
        """Get IDs of researchers the given researcher follows."""
        with self._get_connection() as conn:
            rows = conn.execute(
                "SELECT followed_id FROM follow_graph WHERE follower_id = ?",
                (researcher_id,),
            ).fetchall()
            return [row["followed_id"] for row in rows]

    # =========================================================================
    # Blog post operations
    # =========================================================================

    def upsert_blog_post(self, post: BlogPost) -> int:
        """Insert or update a blog post."""
        with self._get_connection() as conn:
            cursor = conn.execute(
                """
                INSERT INTO blog_posts (
                    source, url, title, content, summary, authors,
                    published_date, relevance_score, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(url) DO UPDATE SET
                    title = excluded.title,
                    content = excluded.content,
                    summary = excluded.summary,
                    relevance_score = excluded.relevance_score
                """,
                (
                    post.source,
                    post.url,
                    post.title,
                    post.content,
                    post.summary,
                    json.dumps(post.authors),
                    post.published_date,
                    post.relevance_score,
                    post.created_at,
                ),
            )
            return cursor.lastrowid or 0

    def get_recent_blog_posts(self, days: int = 7, limit: int = 50) -> list[BlogPost]:
        """Get recent blog posts."""
        with self._get_connection() as conn:
            rows = conn.execute(
                """
                SELECT * FROM blog_posts
                WHERE published_date >= datetime('now', ?)
                ORDER BY relevance_score DESC, published_date DESC
                LIMIT ?
                """,
                (f"-{days} days", limit),
            ).fetchall()
            return [self._row_to_blog_post(row) for row in rows]

    def _row_to_blog_post(self, row: sqlite3.Row) -> BlogPost:
        """Convert a database row to a BlogPost object."""
        return BlogPost(
            id=row["id"],
            source=row["source"],
            url=row["url"],
            title=row["title"],
            content=row["content"],
            summary=row["summary"],
            authors=json.loads(row["authors"]) if row["authors"] else [],
            published_date=row["published_date"],
            relevance_score=row["relevance_score"] or 0,
            created_at=row["created_at"],
        )

    # =========================================================================
    # GitHub release operations
    # =========================================================================

    def upsert_github_release(self, release: GitHubRelease) -> int:
        """Insert or update a GitHub release."""
        with self._get_connection() as conn:
            cursor = conn.execute(
                """
                INSERT INTO github_releases (
                    repo_owner, repo_name, release_tag, release_name, body,
                    html_url, published_at, is_prerelease, stars, forks, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(repo_owner, repo_name, release_tag) DO UPDATE SET
                    release_name = excluded.release_name,
                    body = excluded.body,
                    stars = excluded.stars,
                    forks = excluded.forks
                """,
                (
                    release.repo_owner,
                    release.repo_name,
                    release.release_tag,
                    release.release_name,
                    release.body,
                    release.html_url,
                    release.published_at,
                    1 if release.is_prerelease else 0,
                    release.stars,
                    release.forks,
                    release.created_at,
                ),
            )
            return cursor.lastrowid or 0

    def get_recent_releases(self, days: int = 7, limit: int = 50) -> list[GitHubRelease]:
        """Get recent GitHub releases."""
        with self._get_connection() as conn:
            rows = conn.execute(
                """
                SELECT * FROM github_releases
                WHERE published_at >= datetime('now', ?)
                ORDER BY stars DESC, published_at DESC
                LIMIT ?
                """,
                (f"-{days} days", limit),
            ).fetchall()
            return [self._row_to_github_release(row) for row in rows]

    def _row_to_github_release(self, row: sqlite3.Row) -> GitHubRelease:
        """Convert a database row to a GitHubRelease object."""
        return GitHubRelease(
            id=row["id"],
            repo_owner=row["repo_owner"],
            repo_name=row["repo_name"],
            release_tag=row["release_tag"],
            release_name=row["release_name"],
            body=row["body"],
            html_url=row["html_url"],
            published_at=row["published_at"],
            is_prerelease=bool(row["is_prerelease"]),
            stars=row["stars"] or 0,
            forks=row["forks"] or 0,
            created_at=row["created_at"],
        )

    # =========================================================================
    # RSS item operations
    # =========================================================================

    def upsert_rss_item(self, item: RSSItem) -> int:
        """Insert or update an RSS item."""
        with self._get_connection() as conn:
            cursor = conn.execute(
                """
                INSERT INTO rss_items (
                    feed_name, feed_url, item_url, title, description,
                    summary, authors, published_date, relevance_score, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(item_url) DO UPDATE SET
                    title = excluded.title,
                    description = excluded.description,
                    summary = excluded.summary,
                    relevance_score = excluded.relevance_score
                """,
                (
                    item.feed_name,
                    item.feed_url,
                    item.item_url,
                    item.title,
                    item.description,
                    item.summary,
                    json.dumps(item.authors),
                    item.published_date,
                    item.relevance_score,
                    item.created_at,
                ),
            )
            return cursor.lastrowid or 0

    def get_recent_rss_items(self, days: int = 7, limit: int = 100) -> list[RSSItem]:
        """Get recent RSS items."""
        with self._get_connection() as conn:
            rows = conn.execute(
                """
                SELECT * FROM rss_items
                WHERE published_date >= datetime('now', ?)
                ORDER BY relevance_score DESC, published_date DESC
                LIMIT ?
                """,
                (f"-{days} days", limit),
            ).fetchall()
            return [self._row_to_rss_item(row) for row in rows]

    def _row_to_rss_item(self, row: sqlite3.Row) -> RSSItem:
        """Convert a database row to an RSSItem object."""
        return RSSItem(
            id=row["id"],
            feed_name=row["feed_name"],
            feed_url=row["feed_url"],
            item_url=row["item_url"],
            title=row["title"],
            description=row["description"],
            summary=row["summary"],
            authors=json.loads(row["authors"]) if row["authors"] else [],
            published_date=row["published_date"],
            relevance_score=row["relevance_score"] or 0,
            created_at=row["created_at"],
        )

    # =========================================================================
    # Digest operations
    # =========================================================================

    def save_digest(self, digest: Digest) -> int:
        """Save a generated digest."""
        with self._get_connection() as conn:
            cursor = conn.execute(
                """
                INSERT INTO digests (date, highlights_summary, content_json, generated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(date) DO UPDATE SET
                    highlights_summary = excluded.highlights_summary,
                    content_json = excluded.content_json,
                    generated_at = excluded.generated_at
                """,
                (
                    digest.date.date() if isinstance(digest.date, datetime) else digest.date,
                    digest.highlights_summary,
                    digest.to_json(),
                    digest.generated_at,
                ),
            )
            return cursor.lastrowid or 0

    def get_digest(self, date: datetime) -> Optional[Digest]:
        """Get a digest by date."""
        with self._get_connection() as conn:
            row = conn.execute(
                "SELECT * FROM digests WHERE date = ?",
                (date.date() if isinstance(date, datetime) else date,),
            ).fetchone()
            if row and row["content_json"]:
                return Digest.from_json(row["content_json"])
        return None

    # =========================================================================
    # Content cluster operations
    # =========================================================================

    def create_cluster(self, cluster: ContentCluster) -> int:
        """Create a new content cluster."""
        with self._get_connection() as conn:
            cursor = conn.execute(
                """
                INSERT INTO content_clusters (
                    primary_type, primary_id, title, total_engagement,
                    item_count, related_items, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    cluster.primary_type,
                    cluster.primary_id,
                    cluster.title,
                    cluster.total_engagement,
                    cluster.item_count,
                    json.dumps(cluster.related_items),
                    cluster.created_at,
                ),
            )
            return cursor.lastrowid or 0

    # =========================================================================
    # Statistics
    # =========================================================================

    def get_stats(self) -> dict[str, Any]:
        """Get database statistics."""
        with self._get_connection() as conn:
            stats = {}
            for table in ["researchers", "papers", "tweets", "blog_posts", "github_releases", "rss_items"]:
                row = conn.execute(f"SELECT COUNT(*) as count FROM {table}").fetchone()
                stats[table] = row["count"]
            return stats


# Global database instance
_db: Optional[Database] = None


def get_database() -> Database:
    """Get the global database instance."""
    global _db
    if _db is None:
        _db = Database()
    return _db
