"""Configuration management for AI Progress Tracker."""

from pathlib import Path
from typing import Optional

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Anthropic API
    anthropic_api_key: Optional[str] = Field(default=None)

    # Twitter/X API
    twitter_bearer_token: Optional[str] = Field(default=None)
    twitter_api_key: Optional[str] = Field(default=None)
    twitter_api_secret: Optional[str] = Field(default=None)
    twitter_access_token: Optional[str] = Field(default=None)
    twitter_access_token_secret: Optional[str] = Field(default=None)

    # Semantic Scholar API
    semantic_scholar_api_key: Optional[str] = Field(default=None)

    # GitHub API
    github_token: Optional[str] = Field(default=None)

    # Database
    database_path: str = Field(default="data/ai_tracker.db")

    # Application settings
    log_level: str = Field(default="INFO")
    arxiv_max_results: int = Field(default=100)
    twitter_max_tweets_per_user: int = Field(default=100)
    content_lookback_hours: int = Field(default=24)
    claude_model: str = Field(default="claude-sonnet-4-20250514")

    @property
    def database_url(self) -> str:
        """Get the SQLite database URL."""
        return f"sqlite+aiosqlite:///{self.database_path}"

    @property
    def has_twitter_credentials(self) -> bool:
        """Check if Twitter credentials are configured."""
        return bool(self.twitter_bearer_token)

    @property
    def has_anthropic_credentials(self) -> bool:
        """Check if Anthropic credentials are configured."""
        return bool(self.anthropic_api_key)

    @property
    def has_github_credentials(self) -> bool:
        """Check if GitHub credentials are configured."""
        return bool(self.github_token)

    @property
    def has_semantic_scholar_credentials(self) -> bool:
        """Check if Semantic Scholar credentials are configured."""
        return bool(self.semantic_scholar_api_key)


# Global settings instance
_settings: Optional[Settings] = None


def get_settings() -> Settings:
    """Get the global settings instance."""
    global _settings
    if _settings is None:
        _settings = Settings()
    return _settings


def get_project_root() -> Path:
    """Get the project root directory."""
    return Path(__file__).parent.parent


def get_data_dir() -> Path:
    """Get the data directory path."""
    return get_project_root() / "data"


# RIS (Researcher Influence Score) weights
# Based on IDEATION.md recommendations
RIS_WEIGHTS = {
    "citation": 0.25,      # Normalized h-index + recent impact
    "social": 0.30,        # PageRank on follow network
    "recency": 0.20,       # Recent high-impact work
    "institution": 0.15,   # Lab affiliation bonus
    "activity": 0.10,      # Posting/publishing frequency
}

# Content relevance score weights
RELEVANCE_WEIGHTS = {
    "author_ris": 0.30,        # Researcher Influence Score of author(s)
    "engagement": 0.20,        # Normalized likes, RTs, citations
    "topic_relevance": 0.25,   # Embedding similarity to interests
    "novelty": 0.15,           # Dissimilarity to recent content
    "timeliness": 0.10,        # Recency bonus (decays over time)
}

# Institution scores for major AI labs
INSTITUTION_SCORES = {
    "anthropic": 1.0,
    "openai": 1.0,
    "deepmind": 1.0,
    "google": 0.9,
    "meta": 0.9,
    "microsoft": 0.8,
    "stanford": 0.8,
    "berkeley": 0.8,
    "mit": 0.8,
    "cmu": 0.8,
    "toronto": 0.7,
    "mila": 0.7,
}

# Arxiv categories to track
ARXIV_CATEGORIES = [
    "cs.AI",    # Artificial Intelligence
    "cs.LG",    # Machine Learning
    "cs.CL",    # Computation and Language
    "cs.CV",    # Computer Vision
    "cs.NE",    # Neural and Evolutionary Computing
    "stat.ML",  # Machine Learning (Statistics)
]
