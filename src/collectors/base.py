"""Base collector interface for data sources."""

import asyncio
import logging
from abc import ABC, abstractmethod
from datetime import datetime
from typing import Any, Generic, TypeVar

from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)


class CollectedContent(BaseModel):
    """Wrapper for collected content with metadata."""

    content_type: str
    source: str
    raw_data: dict[str, Any] = Field(default_factory=dict)
    collected_at: datetime = Field(default_factory=datetime.utcnow)
    error: str | None = None


class BaseCollector(ABC, Generic[T]):
    """Abstract base class for content collectors."""

    name: str = "base"
    content_type: str = "generic"

    def __init__(self, max_retries: int = 3, retry_delay: float = 1.0):
        """Initialize the collector.

        Args:
            max_retries: Maximum number of retry attempts for failed requests
            retry_delay: Base delay between retries (uses exponential backoff)
        """
        self.max_retries = max_retries
        self.retry_delay = retry_delay
        self.logger = logging.getLogger(f"{__name__}.{self.name}")

    @abstractmethod
    async def collect(self, **kwargs: Any) -> list[T]:
        """Collect content from the source.

        Args:
            **kwargs: Collector-specific parameters

        Returns:
            List of collected content items
        """
        pass

    @abstractmethod
    async def is_available(self) -> bool:
        """Check if the collector is available (has required credentials, etc.).

        Returns:
            True if the collector can be used
        """
        pass

    async def collect_with_retry(self, **kwargs: Any) -> list[T]:
        """Collect content with retry logic.

        Args:
            **kwargs: Collector-specific parameters

        Returns:
            List of collected content items
        """
        last_error: Exception | None = None

        for attempt in range(self.max_retries):
            try:
                return await self.collect(**kwargs)
            except Exception as e:
                last_error = e
                self.logger.warning(
                    f"Attempt {attempt + 1}/{self.max_retries} failed: {e}"
                )
                if attempt < self.max_retries - 1:
                    delay = self.retry_delay * (2**attempt)
                    await asyncio.sleep(delay)

        self.logger.error(f"All {self.max_retries} attempts failed")
        if last_error:
            raise last_error
        return []

    def wrap_content(self, data: dict[str, Any]) -> CollectedContent:
        """Wrap raw data in a CollectedContent object.

        Args:
            data: Raw content data

        Returns:
            CollectedContent wrapper
        """
        return CollectedContent(
            content_type=self.content_type,
            source=self.name,
            raw_data=data,
        )


class RateLimiter:
    """Simple rate limiter for API calls."""

    def __init__(self, calls_per_second: float = 1.0):
        """Initialize the rate limiter.

        Args:
            calls_per_second: Maximum calls per second
        """
        self.min_interval = 1.0 / calls_per_second
        self.last_call: float = 0

    async def acquire(self) -> None:
        """Wait until a call can be made."""
        import time

        now = time.monotonic()
        elapsed = now - self.last_call
        if elapsed < self.min_interval:
            await asyncio.sleep(self.min_interval - elapsed)
        self.last_call = time.monotonic()
