"""Content summarization using Claude API."""

import asyncio
import logging
from typing import Any

import anthropic

from ..config import get_settings
from ..storage.models import BlogPost, Paper, Tweet

logger = logging.getLogger(__name__)


class Summarizer:
    """Summarizes content using Claude API."""

    def __init__(self, model: str | None = None):
        """Initialize the summarizer.

        Args:
            model: Claude model to use (default from config)
        """
        self.settings = get_settings()
        self.model = model or self.settings.claude_model
        self._client: anthropic.AsyncAnthropic | None = None

    @property
    def client(self) -> anthropic.AsyncAnthropic:
        """Get or create the Anthropic client."""
        if self._client is None:
            if not self.settings.anthropic_api_key:
                raise ValueError("Anthropic API key not configured")
            self._client = anthropic.AsyncAnthropic(
                api_key=self.settings.anthropic_api_key
            )
        return self._client

    async def is_available(self) -> bool:
        """Check if the summarizer is available."""
        return self.settings.has_anthropic_credentials

    async def summarize_paper(self, paper: Paper) -> dict[str, str]:
        """Generate a summary for an academic paper.

        Args:
            paper: Paper to summarize

        Returns:
            Dict with 'tldr', 'key_contribution', 'method', 'results', 'significance'
        """
        if not await self.is_available():
            return {"error": "Summarizer not available - API key not configured"}

        prompt = f"""Summarize this AI research paper for an ML practitioner.

Paper Title: {paper.title}

Abstract: {paper.abstract or 'No abstract available'}

Provide your summary in the following format:

TL;DR: (1-2 sentences)

Key Contribution: (What's new/novel about this work)

Method: (Brief overview of the approach)

Results: (Key quantitative results if available)

Significance: (Why this matters for the field)

Be concise and technical. Assume familiarity with ML concepts."""

        try:
            response = await self.client.messages.create(
                model=self.model,
                max_tokens=1000,
                messages=[{"role": "user", "content": prompt}],
            )

            text = response.content[0].text
            return self._parse_paper_summary(text)

        except anthropic.APIError as e:
            logger.error(f"API error summarizing paper: {e}")
            return {"error": str(e)}

    async def summarize_papers_batch(
        self,
        papers: list[Paper],
        topic: str | None = None,
    ) -> str:
        """Generate a unified summary for multiple related papers.

        Args:
            papers: List of papers to summarize
            topic: Optional topic label

        Returns:
            Summary text
        """
        if not await self.is_available():
            return "Summarizer not available - API key not configured"

        if not papers:
            return "No papers to summarize"

        papers_text = "\n\n".join(
            f"Paper {i+1}: {p.title}\nAbstract: {p.abstract or 'No abstract'}"
            for i, p in enumerate(papers[:10])  # Limit to 10 papers
        )

        topic_str = f" on {topic}" if topic else ""

        prompt = f"""Here are {len(papers)} recent AI research papers{topic_str}.
Provide a unified summary highlighting the most important developments and common themes.

{papers_text}

Provide:
1. Executive summary (2-3 sentences on the overall theme)
2. Top 3 most important papers and why
3. Key trends or patterns across papers
4. Notable methods or techniques introduced

Be concise and focus on what's most significant for ML practitioners."""

        try:
            response = await self.client.messages.create(
                model=self.model,
                max_tokens=1500,
                messages=[{"role": "user", "content": prompt}],
            )
            return response.content[0].text

        except anthropic.APIError as e:
            logger.error(f"API error in batch summarization: {e}")
            return f"Error generating summary: {e}"

    async def summarize_tweets(
        self,
        tweets: list[Tweet],
        topic: str | None = None,
    ) -> str:
        """Summarize a collection of tweets about a topic or paper.

        Args:
            tweets: List of tweets to summarize
            topic: Optional topic/paper being discussed

        Returns:
            Summary text
        """
        if not await self.is_available():
            return "Summarizer not available - API key not configured"

        if not tweets:
            return "No tweets to summarize"

        tweets_text = "\n\n".join(
            f"@{t.author_handle}: {t.content}"
            for t in tweets[:20]  # Limit to 20 tweets
        )

        topic_str = f" about {topic}" if topic else ""

        prompt = f"""These tweets discuss AI developments{topic_str}. Summarize the key points and any notable opinions or debates.

Tweets:
{tweets_text}

Provide:
1. Main points being made
2. Any disagreements or debates
3. Notable insights from specific researchers (mention names)

Be concise and highlight the most interesting/important perspectives."""

        try:
            response = await self.client.messages.create(
                model=self.model,
                max_tokens=800,
                messages=[{"role": "user", "content": prompt}],
            )
            return response.content[0].text

        except anthropic.APIError as e:
            logger.error(f"API error summarizing tweets: {e}")
            return f"Error generating summary: {e}"

    async def generate_digest_summary(
        self,
        papers: list[Paper],
        tweets: list[Tweet],
        blogs: list[BlogPost],
    ) -> str:
        """Generate an executive summary for a daily digest.

        Args:
            papers: Top papers of the day
            tweets: Notable tweets
            blogs: Lab blog posts

        Returns:
            Executive summary text
        """
        if not await self.is_available():
            return "Summarizer not available - API key not configured"

        # Build context
        papers_text = "\n".join(
            f"- {p.title}" for p in papers[:5]
        ) if papers else "No notable papers"

        tweets_text = "\n".join(
            f"- @{t.author_handle}: {t.content[:100]}..."
            for t in tweets[:5]
        ) if tweets else "No notable tweets"

        blogs_text = "\n".join(
            f"- [{b.source}] {b.title}" for b in blogs[:5]
        ) if blogs else "No lab updates"

        prompt = f"""Generate a brief executive summary of today's AI developments for an AI researcher.

Top Papers:
{papers_text}

Notable Tweets:
{tweets_text}

Lab Updates:
{blogs_text}

Write 3-5 sentences highlighting the most important developments, themes, and any breaking news.
Be direct and informative. Focus on what an AI researcher would find most valuable."""

        try:
            response = await self.client.messages.create(
                model=self.model,
                max_tokens=500,
                messages=[{"role": "user", "content": prompt}],
            )
            return response.content[0].text

        except anthropic.APIError as e:
            logger.error(f"API error generating digest summary: {e}")
            return f"Error generating summary: {e}"

    def _parse_paper_summary(self, text: str) -> dict[str, str]:
        """Parse structured paper summary from model output.

        Args:
            text: Model output text

        Returns:
            Dict with summary components
        """
        result = {
            "full_summary": text,
            "tldr": "",
            "key_contribution": "",
            "method": "",
            "results": "",
            "significance": "",
        }

        # Parse sections
        sections = {
            "tldr": ["TL;DR:", "TLDR:", "Summary:"],
            "key_contribution": ["Key Contribution:", "Contribution:", "Novel:"],
            "method": ["Method:", "Approach:", "Methodology:"],
            "results": ["Results:", "Key Results:", "Findings:"],
            "significance": ["Significance:", "Impact:", "Why it matters:"],
        }

        lines = text.split("\n")
        current_section = None
        current_content = []

        for line in lines:
            line = line.strip()
            if not line:
                continue

            # Check if this line starts a new section
            found_section = None
            for section_key, markers in sections.items():
                for marker in markers:
                    if line.lower().startswith(marker.lower()):
                        found_section = section_key
                        # Get content after marker
                        content = line[len(marker):].strip()
                        break
                if found_section:
                    break

            if found_section:
                # Save previous section
                if current_section and current_content:
                    result[current_section] = " ".join(current_content)

                # Start new section
                current_section = found_section
                current_content = [content] if content else []
            elif current_section:
                current_content.append(line)

        # Save last section
        if current_section and current_content:
            result[current_section] = " ".join(current_content)

        return result

    async def close(self) -> None:
        """Close the client."""
        if self._client:
            await self._client.close()
            self._client = None
