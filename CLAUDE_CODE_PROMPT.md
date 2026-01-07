# Claude Code Prompt: AI Progress Tracker

Copy and paste this prompt into Claude Code to begin development.

---

## Initial Prompt

```
I want to build an AI Progress Tracker - a tool that provides daily summaries of AI research and developments. The tool should:

1. **Collect content from multiple sources:**
   - Arxiv papers (cs.AI, cs.LG, cs.CL, stat.ML categories)
   - Twitter/X posts from AI researchers
   - GitHub releases from major AI projects
   - Blog posts from AI labs (OpenAI, Anthropic, DeepMind, Meta AI, Google)
   - RSS feeds (Papers With Code, Import AI, etc.)

2. **Rank researchers using a Researcher Influence Score (RIS):**
   - Citation metrics (h-index, recent citations) from Semantic Scholar
   - Social graph analysis (PageRank on Twitter follow network)
   - Institution affiliation bonus
   - Recent activity/impact weighting
   
3. **Filter and prioritize content:**
   - Score each piece of content based on author RIS
   - Cluster similar content (e.g., multiple tweets about the same paper)
   - Deduplicate across sources
   - Rank by composite relevance score

4. **Generate summaries using Claude API:**
   - Daily digest with hierarchical summaries
   - Key papers with TL;DR + detailed breakdown
   - Notable tweets and discussions
   - Lab announcements and releases

5. **Deliver via multiple channels:**
   - Email digest (morning delivery)
   - Simple web UI for browsing
   - JSON API for integrations

Please read the CLAUDE.md file I've created, then help me build this step by step. Start by:

1. Setting up the project structure with pyproject.toml
2. Creating the database models (SQLite for now, can migrate later)
3. Building the Arxiv collector first (it's the most reliable data source)
4. Then we'll iterate on other components

Use Python with these libraries:
- `httpx` for async HTTP
- `sqlalchemy` for database
- `pydantic` for data validation
- `anthropic` for Claude API
- `networkx` for graph analysis
- `scikit-learn` for clustering/embeddings

Focus on clean, modular code. Each collector should be independent and testable.
```

---

## Follow-up Prompts

Use these prompts as you progress through development:

### After Project Setup

```
Great, the project structure is set up. Now let's build the researcher ranking system:

1. Create a Semantic Scholar client that can:
   - Look up researchers by name or ID
   - Fetch their h-index and citation counts
   - Get their recent papers with citation counts

2. Create a simple PageRank implementation for the social graph:
   - Store follow relationships as edges
   - Compute PageRank scores
   - Handle incremental updates

3. Create a composite scorer that combines:
   - Normalized citation score (0-1)
   - PageRank score (0-1)
   - Institution multiplier (1.0-1.5)
   - Recency decay factor

Start with the Semantic Scholar client.
```

### For Twitter Integration

```
Now let's tackle the Twitter/social media integration. Given the API costs, let's be strategic:

1. Create a flexible social collector that can work with:
   - Twitter API (if available)
   - Bluesky API (free, growing AI community)
   - A manual CSV import for static lists

2. For the follow graph, implement:
   - Batch fetching of follower lists
   - Caching to minimize API calls
   - Incremental updates (only fetch changes)

3. Create a tweet/post collector that:
   - Filters for AI-related content
   - Extracts paper links (arxiv, openreview)
   - Tracks engagement metrics

Start with Bluesky since it's free - we can add Twitter later.
```

### For Content Processing

```
Let's build the content processing pipeline:

1. Deduplication:
   - Use embeddings to find similar content
   - Group tweets/posts about the same paper
   - Merge metadata from multiple sources

2. Relevance scoring:
   - Compute embedding similarity to AI topic vectors
   - Weight by author RIS score
   - Apply engagement multipliers
   - Add novelty bonus for unique content

3. Clustering:
   - Group related papers by topic
   - Identify paper "threads" (paper + commentary)
   - Create topic categories for the digest

Use sentence-transformers for embeddings. Start with the deduplication logic.
```

### For Summarization

```
Now let's build the Claude-powered summarization:

1. Create a summarizer class that:
   - Takes a batch of related content
   - Generates TL;DR (1-2 sentences)
   - Generates detailed summary (2-3 paragraphs)
   - Extracts key claims and findings

2. Build the daily digest generator:
   - Select top N items by relevance score
   - Group into categories (papers, discussions, releases)
   - Generate section summaries
   - Create executive summary for the whole day

3. Implement token-efficient batching:
   - Group similar items to summarize together
   - Cache summaries to avoid re-processing
   - Handle rate limits gracefully

Here's the prompt template I want to use for paper summaries:
[Include your preferred summarization prompt]
```

### For Delivery

```
Finally, let's build the delivery mechanisms:

1. Email digest:
   - HTML template with clean formatting
   - Sections: Executive Summary, Top Papers, Notable Discussions, Lab News
   - Links to full content
   - Unsubscribe/preferences link

2. Simple web UI:
   - FastAPI backend
   - Basic HTML/CSS frontend (no framework needed)
   - Browse by date, filter by topic/source
   - Search functionality

3. JSON API:
   - GET /digest/{date} - full digest
   - GET /papers?date=X&limit=N - papers only
   - GET /researchers - ranked researcher list
   - Proper pagination and filtering

Start with the email digest since that's the primary delivery method.
```

---

## Debugging Prompts

```
The [component] isn't working correctly. Here's what's happening:
[Describe the issue]

Can you help me debug this? Let's:
1. Add logging to trace the issue
2. Write a test case that reproduces it
3. Fix the root cause
```

```
I'm hitting rate limits with [API]. Can you help me implement:
1. Exponential backoff with jitter
2. Request caching with TTL
3. Batch requests where possible
```

---

## Testing Prompts

```
Let's add tests for [component]:
1. Unit tests for core logic
2. Integration tests with mocked API responses
3. A fixture with sample data

Use pytest and pytest-asyncio for async tests.
```

---

## Optimization Prompts

```
The daily digest is taking too long to generate. Let's optimize:
1. Profile the current pipeline to find bottlenecks
2. Add parallel processing where possible
3. Implement smarter caching
4. Consider pre-computing expensive operations
```
