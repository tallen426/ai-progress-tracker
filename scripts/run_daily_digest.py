#!/usr/bin/env python3
"""Run the daily digest pipeline."""

import argparse
import asyncio
import json
import logging
import sys
from datetime import datetime
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from src.main import AIProgressTracker, run_daily_digest, run_full_update

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)


async def run_digest(
    full: bool = False,
    no_collect: bool = False,
    no_summarize: bool = False,
    output_file: str | None = None,
) -> dict:
    """Run the digest pipeline.

    Args:
        full: Run full update including rankings
        no_collect: Skip content collection
        no_summarize: Skip AI summarization
        output_file: Path to save output JSON

    Returns:
        Pipeline results
    """
    logger.info(f"Starting digest pipeline at {datetime.now()}")

    if full:
        logger.info("Running full update (including rankings)...")
        results = await run_full_update()
    else:
        tracker = AIProgressTracker()
        try:
            results = await tracker.run_daily_pipeline(
                collect=not no_collect,
                score=True,
                summarize=not no_summarize,
            )
        finally:
            await tracker.close()

    # Save output
    if output_file:
        output_path = Path(output_file)
    else:
        output_path = Path(f"digest_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json")

    with open(output_path, "w") as f:
        json.dump(results, f, indent=2, default=str)

    logger.info(f"Results saved to {output_path}")
    return results


def print_summary(results: dict) -> None:
    """Print a summary of the results."""
    print("\n" + "=" * 60)
    print("DIGEST PIPELINE COMPLETE")
    print("=" * 60)

    if results.get("status") == "success":
        print(f"\nStatus: SUCCESS")
    else:
        print(f"\nStatus: FAILED - {results.get('error', 'Unknown error')}")
        return

    # Collection stats
    collection = results.get("collection", {})
    if collection:
        print("\nCollection:")
        print(f"  Papers: {collection.get('papers', 0)}")
        print(f"  Tweets: {collection.get('tweets', 0)}")
        print(f"  Blog posts: {collection.get('blogs', 0)}")
        print(f"  RSS items: {collection.get('rss', 0)}")
        print(f"  GitHub releases: {collection.get('releases', 0)}")

    # Processing stats
    processing = results.get("processing", {})
    if processing:
        print("\nProcessing:")
        print(f"  Items scored: {processing.get('scored_items', 0)}")
        print(f"  Clusters created: {processing.get('clusters_created', 0)}")

    # Output stats
    output = results.get("output", {})
    if output:
        print("\nOutput:")
        print(f"  Papers in digest: {output.get('papers_included', 0)}")
        print(f"  Tweets in digest: {output.get('tweets_included', 0)}")

    # Rankings (if full update)
    rankings = results.get("rankings", {})
    if rankings:
        print("\nRankings:")
        print(f"  Researchers scored: {rankings.get('researchers_scored', 0)}")
        if rankings.get("top_researcher"):
            top = rankings["top_researcher"]
            print(f"  Top researcher: {top['name']} (score: {top['score']:.3f})")

    print("\n" + "=" * 60)


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="Run the AI Progress Tracker daily digest pipeline"
    )
    parser.add_argument(
        "--full",
        action="store_true",
        help="Run full update including researcher rankings",
    )
    parser.add_argument(
        "--no-collect",
        action="store_true",
        help="Skip content collection (use existing data)",
    )
    parser.add_argument(
        "--no-summarize",
        action="store_true",
        help="Skip AI summarization",
    )
    parser.add_argument(
        "-o", "--output",
        type=str,
        help="Output file path for results JSON",
    )
    parser.add_argument(
        "-v", "--verbose",
        action="store_true",
        help="Enable verbose logging",
    )

    args = parser.parse_args()

    if args.verbose:
        logging.getLogger().setLevel(logging.DEBUG)

    try:
        results = asyncio.run(run_digest(
            full=args.full,
            no_collect=args.no_collect,
            no_summarize=args.no_summarize,
            output_file=args.output,
        ))
        print_summary(results)

    except KeyboardInterrupt:
        print("\nInterrupted by user")
        sys.exit(1)
    except Exception as e:
        logger.exception(f"Pipeline failed: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
