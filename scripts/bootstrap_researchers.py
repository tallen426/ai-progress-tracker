#!/usr/bin/env python3
"""Bootstrap researcher database from seed file."""

import json
import logging
import sys
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from src.config import get_data_dir
from src.storage.database import get_database
from src.storage.models import Researcher

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def load_seed_data(seed_file: Path) -> dict:
    """Load seed data from JSON file."""
    with open(seed_file) as f:
        return json.load(f)


def bootstrap_researchers(seed_file: Path | None = None) -> int:
    """Bootstrap researcher database from seed file.

    Args:
        seed_file: Path to seed JSON file (default: data/seed_researchers.json)

    Returns:
        Number of researchers added
    """
    if seed_file is None:
        # Try multiple locations
        possible_paths = [
            Path(__file__).parent.parent / "data" / "seed_researchers.json",
            Path(__file__).parent.parent / "seed_researchers.json",
            get_data_dir() / "seed_researchers.json",
        ]
        for path in possible_paths:
            if path.exists():
                seed_file = path
                break

    if seed_file is None or not seed_file.exists():
        logger.error("Seed file not found")
        return 0

    logger.info(f"Loading seed data from {seed_file}")
    data = load_seed_data(seed_file)

    db = get_database()
    count = 0

    # Process researchers
    for category in data.get("researchers", []):
        cat_name = category.get("category", "unknown")
        for person in category.get("people", []):
            researcher = Researcher(
                name=person.get("name", ""),
                twitter_handle=person.get("twitter"),
                semantic_scholar_id=person.get("semantic_scholar_id"),
                category=cat_name,
            )

            try:
                db.upsert_researcher(researcher)
                count += 1
                logger.debug(f"Added researcher: {researcher.name}")
            except Exception as e:
                logger.warning(f"Error adding {researcher.name}: {e}")

    logger.info(f"Bootstrapped {count} researchers")

    # Log statistics
    stats = db.get_stats()
    logger.info(f"Database now has {stats['researchers']} researchers")

    return count


def main():
    """Main entry point."""
    seed_file = None
    if len(sys.argv) > 1:
        seed_file = Path(sys.argv[1])

    count = bootstrap_researchers(seed_file)
    print(f"Bootstrapped {count} researchers")


if __name__ == "__main__":
    main()
