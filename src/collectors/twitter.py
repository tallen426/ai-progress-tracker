"""Twitter/X collector using Tweepy."""

import asyncio
import re
from datetime import datetime, timedelta
from typing import Any

import tweepy
from tweepy import errors as tweepy_errors

from ..config import get_settings
from ..storage.models import Tweet
from .arxiv import extract_arxiv_ids_from_text
from .base import BaseCollector, RateLimiter


class TwitterCollector(BaseCollector[Tweet]):
    """Collector for tweets from Twitter/X API."""

    name = "twitter"
    content_type = "tweet"

    def __init__(self):
        """Initialize the Twitter collector."""
        super().__init__()
        self.settings = get_settings()
        self._client: tweepy.Client | None = None
        self.rate_limiter = RateLimiter(calls_per_second=0.5)  # Conservative rate limit

    @property
    def client(self) -> tweepy.Client:
        """Get or create the Tweepy client."""
        if self._client is None:
            if not self.settings.has_twitter_credentials:
                raise ValueError("Twitter credentials not configured")

            self._client = tweepy.Client(
                bearer_token=self.settings.twitter_bearer_token,
                consumer_key=self.settings.twitter_api_key,
                consumer_secret=self.settings.twitter_api_secret,
                access_token=self.settings.twitter_access_token,
                access_token_secret=self.settings.twitter_access_token_secret,
                wait_on_rate_limit=True,
            )
        return self._client

    async def is_available(self) -> bool:
        """Check if Twitter credentials are configured."""
        return self.settings.has_twitter_credentials

    async def collect(
        self,
        usernames: list[str] | None = None,
        hours_back: int = 24,
        max_per_user: int | None = None,
    ) -> list[Tweet]:
        """Collect tweets from specified users.

        Args:
            usernames: List of Twitter usernames to collect from
            hours_back: Number of hours to look back
            max_per_user: Maximum tweets per user (default from config)

        Returns:
            List of Tweet objects
        """
        if not await self.is_available():
            self.logger.warning("Twitter collector not available - credentials not configured")
            return []

        if not usernames:
            self.logger.warning("No usernames provided to Twitter collector")
            return []

        max_tweets = max_per_user or self.settings.twitter_max_tweets_per_user
        tweets: list[Tweet] = []

        for username in usernames:
            try:
                user_tweets = await self._collect_user_tweets(
                    username, hours_back, max_tweets
                )
                tweets.extend(user_tweets)
            except tweepy_errors.TweepyException as e:
                self.logger.error(f"Error collecting tweets for @{username}: {e}")
                continue

        self.logger.info(f"Collected {len(tweets)} tweets from {len(usernames)} users")
        return tweets

    async def _collect_user_tweets(
        self,
        username: str,
        hours_back: int,
        max_results: int,
    ) -> list[Tweet]:
        """Collect tweets from a single user.

        Args:
            username: Twitter username (without @)
            hours_back: Number of hours to look back
            max_results: Maximum tweets to collect

        Returns:
            List of Tweet objects
        """
        # Get user ID first
        await self.rate_limiter.acquire()

        user_response = await asyncio.get_event_loop().run_in_executor(
            None,
            lambda: self.client.get_user(username=username),
        )

        if not user_response.data:
            self.logger.warning(f"User @{username} not found")
            return []

        user = user_response.data
        user_id = user.id

        # Calculate start time
        start_time = datetime.utcnow() - timedelta(hours=hours_back)

        # Get tweets
        await self.rate_limiter.acquire()

        tweets_response = await asyncio.get_event_loop().run_in_executor(
            None,
            lambda: self.client.get_users_tweets(
                id=user_id,
                start_time=start_time,
                max_results=min(max_results, 100),  # API limit is 100
                tweet_fields=[
                    "id",
                    "text",
                    "created_at",
                    "public_metrics",
                    "entities",
                    "referenced_tweets",
                ],
                expansions=["referenced_tweets.id"],
            ),
        )

        if not tweets_response.data:
            return []

        tweets = []
        for tweet_data in tweets_response.data:
            tweet = self._parse_tweet(tweet_data, username, user.name)
            tweets.append(tweet)

        return tweets

    async def collect_by_search(
        self,
        query: str,
        hours_back: int = 24,
        max_results: int = 100,
    ) -> list[Tweet]:
        """Search for tweets matching a query.

        Args:
            query: Search query string
            hours_back: Number of hours to look back
            max_results: Maximum tweets to return

        Returns:
            List of Tweet objects
        """
        if not await self.is_available():
            return []

        start_time = datetime.utcnow() - timedelta(hours=hours_back)

        await self.rate_limiter.acquire()

        response = await asyncio.get_event_loop().run_in_executor(
            None,
            lambda: self.client.search_recent_tweets(
                query=query,
                start_time=start_time,
                max_results=min(max_results, 100),
                tweet_fields=[
                    "id",
                    "text",
                    "created_at",
                    "public_metrics",
                    "entities",
                    "author_id",
                ],
                expansions=["author_id"],
                user_fields=["username", "name"],
            ),
        )

        if not response.data:
            return []

        # Build user lookup
        users = {}
        if response.includes and "users" in response.includes:
            for user in response.includes["users"]:
                users[user.id] = (user.username, user.name)

        tweets = []
        for tweet_data in response.data:
            author_info = users.get(tweet_data.author_id, (None, None))
            tweet = self._parse_tweet(tweet_data, author_info[0], author_info[1])
            tweets.append(tweet)

        return tweets

    async def get_user_following(self, username: str, max_results: int = 1000) -> list[dict[str, Any]]:
        """Get list of users that a user follows.

        Args:
            username: Twitter username
            max_results: Maximum users to return

        Returns:
            List of user info dicts with 'id', 'username', 'name'
        """
        if not await self.is_available():
            return []

        # Get user ID first
        await self.rate_limiter.acquire()

        user_response = await asyncio.get_event_loop().run_in_executor(
            None,
            lambda: self.client.get_user(username=username),
        )

        if not user_response.data:
            return []

        user_id = user_response.data.id

        # Get following list (paginated)
        following = []
        pagination_token = None

        while len(following) < max_results:
            await self.rate_limiter.acquire()

            response = await asyncio.get_event_loop().run_in_executor(
                None,
                lambda: self.client.get_users_following(
                    id=user_id,
                    max_results=min(1000, max_results - len(following)),
                    pagination_token=pagination_token,
                    user_fields=["username", "name", "public_metrics"],
                ),
            )

            if not response.data:
                break

            for user in response.data:
                following.append({
                    "id": user.id,
                    "username": user.username,
                    "name": user.name,
                })

            if not response.meta or "next_token" not in response.meta:
                break

            pagination_token = response.meta["next_token"]

        return following

    async def get_user_followers(self, username: str, max_results: int = 1000) -> list[dict[str, Any]]:
        """Get list of users following a user.

        Args:
            username: Twitter username
            max_results: Maximum users to return

        Returns:
            List of user info dicts with 'id', 'username', 'name'
        """
        if not await self.is_available():
            return []

        # Get user ID first
        await self.rate_limiter.acquire()

        user_response = await asyncio.get_event_loop().run_in_executor(
            None,
            lambda: self.client.get_user(username=username),
        )

        if not user_response.data:
            return []

        user_id = user_response.data.id

        # Get followers list (paginated)
        followers = []
        pagination_token = None

        while len(followers) < max_results:
            await self.rate_limiter.acquire()

            response = await asyncio.get_event_loop().run_in_executor(
                None,
                lambda: self.client.get_users_followers(
                    id=user_id,
                    max_results=min(1000, max_results - len(followers)),
                    pagination_token=pagination_token,
                    user_fields=["username", "name", "public_metrics"],
                ),
            )

            if not response.data:
                break

            for user in response.data:
                followers.append({
                    "id": user.id,
                    "username": user.username,
                    "name": user.name,
                })

            if not response.meta or "next_token" not in response.meta:
                break

            pagination_token = response.meta["next_token"]

        return followers

    def _parse_tweet(
        self,
        tweet_data: Any,
        username: str | None,
        display_name: str | None,
    ) -> Tweet:
        """Parse a tweet response into a Tweet object.

        Args:
            tweet_data: Tweepy tweet data
            username: Author's username
            display_name: Author's display name

        Returns:
            Tweet object
        """
        # Extract URLs from entities
        urls = []
        hashtags = []
        mentions = []

        if hasattr(tweet_data, "entities") and tweet_data.entities:
            entities = tweet_data.entities

            if "urls" in entities:
                urls = [u["expanded_url"] for u in entities["urls"] if "expanded_url" in u]

            if "hashtags" in entities:
                hashtags = [h["tag"] for h in entities["hashtags"]]

            if "mentions" in entities:
                mentions = [m["username"] for m in entities["mentions"]]

        # Extract engagement metrics
        metrics = tweet_data.public_metrics if hasattr(tweet_data, "public_metrics") else {}

        # Extract referenced Arxiv papers
        text = tweet_data.text or ""
        arxiv_ids = extract_arxiv_ids_from_text(text)
        for url in urls:
            arxiv_ids.extend(extract_arxiv_ids_from_text(url))
        arxiv_ids = list(set(arxiv_ids))

        # Parse created_at
        created_at = None
        if hasattr(tweet_data, "created_at") and tweet_data.created_at:
            created_at = tweet_data.created_at
            if created_at.tzinfo:
                created_at = created_at.replace(tzinfo=None)

        return Tweet(
            tweet_id=str(tweet_data.id),
            author_id=str(tweet_data.author_id) if hasattr(tweet_data, "author_id") else None,
            author_handle=username,
            author_name=display_name,
            content=text,
            likes=metrics.get("like_count", 0),
            retweets=metrics.get("retweet_count", 0),
            replies=metrics.get("reply_count", 0),
            quotes=metrics.get("quote_count", 0),
            urls=urls,
            hashtags=hashtags,
            mentioned_users=mentions,
            referenced_papers=arxiv_ids,
            tweet_created_at=created_at,
        )
