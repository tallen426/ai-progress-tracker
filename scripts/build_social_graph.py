#!/usr/bin/env python3
"""Build social follow graph from Twitter."""

import asyncio
import logging
import sys
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from src.ranking.social_graph import SocialGraphBuilder
from src.storage.database import get_database

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


async def build_graph(max_per_user: int = 500) -> dict:
    """Build the social follow graph.

    Args:
        max_per_user: Maximum follows to fetch per user

    Returns:
        Results dict with statistics
    """
    db = get_database()
    builder = SocialGraphBuilder(db)

    results = {
        "available": False,
        "edges_added": 0,
        "stats": {},
    }

    # Check if Twitter is available
    if not await builder.is_available():
        logger.warning("Twitter API not available - cannot build social graph")
        logger.info("Configure TWITTER_BEARER_TOKEN in .env to enable")
        return results

    results["available"] = True

    # Build the graph
    logger.info("Building social follow graph...")
    edges = await builder.build_graph(max_per_user=max_per_user)
    results["edges_added"] = edges

    # Get statistics
    stats = builder.get_graph_stats()
    results["stats"] = stats

    logger.info(f"Added {edges} follow relationships")
    logger.info(f"Total edges: {stats['total_edges']}")
    logger.info(f"Average follows per user: {stats['avg_follows_per_user']:.1f}")

    # Show top followed
    if stats.get("top_followed"):
        logger.info("\nTop followed researchers:")
        for r in stats["top_followed"][:5]:
            logger.info(f"  {r['name']}: {r['follower_count']} followers")

    return results


async def discover_researchers(min_followers: int = 3) -> list:
    """Discover potential new researchers to track.

    Args:
        min_followers: Minimum follows from tracked researchers

    Returns:
        List of candidate researchers
    """
    db = get_database()
    builder = SocialGraphBuilder(db)

    if not await builder.is_available():
        logger.warning("Twitter API not available")
        return []

    logger.info("Discovering potential new researchers...")
    candidates = await builder.discover_new_researchers(
        min_followers_from_seed=min_followers
    )

    if candidates:
        logger.info(f"\nFound {len(candidates)} potential researchers to track:")
        for c in candidates[:10]:
            followers = ", ".join(c["followed_by"][:3])
            logger.info(f"  @{c['username']} ({c['name']}) - followed by {followers}")

    return candidates


async def main():
    """Main entry point."""
    import argparse

    parser = argparse.ArgumentParser(description="Build social follow graph")
    parser.add_argument("--discover", action="store_true", help="Discover new researchers")
    parser.add_argument("--max-follows", type=int, default=500, help="Max follows per user")
    args = parser.parse_args()

    if args.discover:
        candidates = await discover_researchers()
        print(f"\nFound {len(candidates)} candidates")
    else:
        results = await build_graph(max_per_user=args.max_follows)
        print(f"\nResults: {results}")


if __name__ == "__main__":
    asyncio.run(main())
