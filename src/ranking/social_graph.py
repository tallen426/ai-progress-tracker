"""Social graph builder for researcher follow networks."""

import asyncio
import logging
from datetime import datetime
from typing import Any

from ..collectors.twitter import TwitterCollector
from ..storage.database import Database
from ..storage.models import FollowRelation, Researcher

logger = logging.getLogger(__name__)


class SocialGraphBuilder:
    """Builder for researcher social follow graph."""

    def __init__(self, db: Database):
        """Initialize the social graph builder.

        Args:
            db: Database instance
        """
        self.db = db
        self.twitter = TwitterCollector()
        self._researcher_cache: dict[str, int] = {}  # twitter_handle -> researcher_id

    async def is_available(self) -> bool:
        """Check if Twitter API is available."""
        return await self.twitter.is_available()

    def _build_researcher_cache(self) -> None:
        """Build cache of twitter handles to researcher IDs."""
        researchers = self.db.get_all_researchers()
        self._researcher_cache = {
            r.twitter_handle.lower(): r.id
            for r in researchers
            if r.twitter_handle and r.id
        }

    async def build_graph(
        self,
        seed_handles: list[str] | None = None,
        max_per_user: int = 1000,
    ) -> int:
        """Build follow graph from seed researchers.

        Args:
            seed_handles: Twitter handles to start from (default: all in DB)
            max_per_user: Maximum follows to fetch per user

        Returns:
            Number of follow relationships added
        """
        if not await self.is_available():
            logger.warning("Twitter API not available - cannot build social graph")
            return 0

        self._build_researcher_cache()

        if seed_handles is None:
            seed_handles = list(self._researcher_cache.keys())

        total_added = 0

        for handle in seed_handles:
            if handle.lower() not in self._researcher_cache:
                logger.warning(f"Handle @{handle} not in researcher database, skipping")
                continue

            try:
                added = await self._process_user_follows(handle, max_per_user)
                total_added += added
                logger.info(f"Processed @{handle}: added {added} relationships")
            except Exception as e:
                logger.error(f"Error processing @{handle}: {e}")
                continue

        logger.info(f"Built social graph: {total_added} total relationships added")
        return total_added

    async def _process_user_follows(self, handle: str, max_results: int) -> int:
        """Process follows for a single user.

        Args:
            handle: Twitter handle
            max_results: Maximum follows to fetch

        Returns:
            Number of relationships added
        """
        follower_id = self._researcher_cache.get(handle.lower())
        if follower_id is None:
            return 0

        # Get who this user follows
        following = await self.twitter.get_user_following(handle, max_results)

        added = 0
        for user_info in following:
            followed_handle = user_info.get("username", "").lower()

            # Only track if the followed user is also a researcher we track
            if followed_handle in self._researcher_cache:
                followed_id = self._researcher_cache[followed_handle]

                relation = FollowRelation(
                    follower_id=follower_id,
                    followed_id=followed_id,
                    follower_handle=handle,
                    followed_handle=followed_handle,
                )
                self.db.add_follow_relation(relation)
                added += 1

        return added

    async def discover_new_researchers(
        self,
        min_followers_from_seed: int = 3,
        max_candidates: int = 100,
    ) -> list[dict[str, Any]]:
        """Discover potential new researchers to track.

        Finds accounts followed by multiple seed researchers.

        Args:
            min_followers_from_seed: Minimum follows from known researchers
            max_candidates: Maximum candidates to return

        Returns:
            List of candidate user info dicts
        """
        if not await self.is_available():
            return []

        self._build_researcher_cache()
        seed_handles = list(self._researcher_cache.keys())

        # Count follows per external account
        follow_counts: dict[str, dict[str, Any]] = {}

        for handle in seed_handles[:20]:  # Limit for API rate limits
            try:
                following = await self.twitter.get_user_following(handle, 500)
            except Exception as e:
                logger.error(f"Error getting following for @{handle}: {e}")
                continue

            for user_info in following:
                username = user_info.get("username", "").lower()

                # Skip if already a tracked researcher
                if username in self._researcher_cache:
                    continue

                if username not in follow_counts:
                    follow_counts[username] = {
                        "username": user_info.get("username"),
                        "name": user_info.get("name"),
                        "id": user_info.get("id"),
                        "followed_by": [],
                    }
                follow_counts[username]["followed_by"].append(handle)

        # Filter and sort by follow count
        candidates = [
            info for info in follow_counts.values()
            if len(info["followed_by"]) >= min_followers_from_seed
        ]
        candidates.sort(key=lambda x: len(x["followed_by"]), reverse=True)

        return candidates[:max_candidates]

    def get_graph_stats(self) -> dict[str, Any]:
        """Get statistics about the current social graph.

        Returns:
            Dict with graph statistics
        """
        edges = self.db.get_follow_graph()
        researchers = self.db.get_all_researchers()

        # Count edges per node
        in_degree: dict[int, int] = {}
        out_degree: dict[int, int] = {}

        for follower_id, followed_id in edges:
            out_degree[follower_id] = out_degree.get(follower_id, 0) + 1
            in_degree[followed_id] = in_degree.get(followed_id, 0) + 1

        # Find top followed researchers
        researcher_lookup = {r.id: r for r in researchers}
        top_followed = sorted(
            [(rid, count) for rid, count in in_degree.items()],
            key=lambda x: x[1],
            reverse=True,
        )[:10]

        return {
            "total_researchers": len(researchers),
            "total_edges": len(edges),
            "researchers_with_follows": len(out_degree),
            "researchers_with_followers": len(in_degree),
            "avg_follows_per_user": sum(out_degree.values()) / max(len(out_degree), 1),
            "avg_followers_per_user": sum(in_degree.values()) / max(len(in_degree), 1),
            "top_followed": [
                {
                    "name": researcher_lookup.get(rid, Researcher(name="Unknown")).name,
                    "follower_count": count,
                }
                for rid, count in top_followed
                if rid in researcher_lookup
            ],
        }

    def get_adjacency_matrix(self) -> tuple[list[int], dict[tuple[int, int], int]]:
        """Get the adjacency matrix representation of the graph.

        Returns:
            Tuple of (node_ids, edge_dict mapping (i,j) to 1)
        """
        edges = self.db.get_follow_graph()
        researchers = self.db.get_all_researchers()

        node_ids = [r.id for r in researchers if r.id]
        node_set = set(node_ids)

        # Build edge dict (filtering to known nodes)
        edge_dict = {}
        for follower_id, followed_id in edges:
            if follower_id in node_set and followed_id in node_set:
                edge_dict[(follower_id, followed_id)] = 1

        return node_ids, edge_dict
