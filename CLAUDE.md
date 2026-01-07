# AI Progress Tracker

## Project Overview

A daily digest tool that aggregates, filters, ranks, and summarizes AI research and developments from multiple sources. The tool uses a researcher influence scoring system to prioritize high-signal content.

## Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                        Data Collection Layer                     │
├──────────┬──────────┬──────────┬──────────┬────────────────────┤
│  Arxiv   │ Twitter/ │ GitHub   │ Lab Blogs│ News/RSS           │
│  API     │ X API    │ API      │ Scrapers │ Feeds              │
└────┬─────┴────┬─────┴────┬─────┴────┬─────┴────────┬───────────┘
     │          │          │          │              │
     ▼          ▼          ▼          ▼              ▼
┌─────────────────────────────────────────────────────────────────┐
│                    Researcher Ranking Engine                     │
│  ┌─────────────┐  ┌─────────────┐  ┌─────────────────────────┐ │
│  │ Citation    │  │ Social Graph│  │ Composite Score         │ │
│  │ Analysis    │  │ Analysis    │  │ Calculator              │ │
│  └─────────────┘  └─────────────┘  └─────────────────────────┘ │
└─────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────────┐
│                    Content Processing Pipeline                   │
│  ┌─────────────┐  ┌─────────────┐  ┌─────────────────────────┐ │
│  │ Deduplication│ │ Relevance   │  │ LLM Summarization       │ │
│  │ & Clustering │ │ Scoring     │  │ (Claude API)            │ │
│  └─────────────┘  └─────────────┘  └─────────────────────────┘ │
└─────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────────┐
│                        Delivery Layer                            │
│  ┌─────────────┐  ┌─────────────┐  ┌─────────────────────────┐ │
│  │ Email Digest│  │ Web UI      │  │ RSS/Webhook             │ │
│  └─────────────┘  └─────────────┘  └─────────────────────────┘ │
└─────────────────────────────────────────────────────────────────┘
```

## Core Components

### 1. Researcher Influence Score (RIS)

The ranking system combines multiple signals:

```
RIS = w1*CitationScore + w2*SocialGraphScore + w3*RecencyScore + w4*InstitutionScore

Where:
- CitationScore: Normalized h-index + recent paper citations
- SocialGraphScore: PageRank on researcher follow graph
- RecencyScore: Weighted average of recent high-impact work
- InstitutionScore: Affiliation with top labs (OpenAI, Anthropic, DeepMind, etc.)
```

### 2. Social Graph Matrix

Build an adjacency matrix of researcher follows:
- Nodes: AI researchers (seeded from a curated list)
- Edges: Follow relationships on Twitter/X
- Apply PageRank to identify central figures
- Track "who follows whom" to find emerging voices

### 3. Content Relevance Scoring

Each piece of content gets scored by:
- Author RIS score
- Topic relevance (embedding similarity to AI keywords)
- Engagement metrics (likes, retweets, citations)
- Novelty (dissimilarity to recent content)

## File Structure

```
ai-progress-tracker/
├── CLAUDE.md
├── README.md
├── pyproject.toml
├── .env.example
├── src/
│   ├── __init__.py
│   ├── main.py
│   ├── collectors/
│   │   ├── __init__.py
│   │   ├── arxiv.py
│   │   ├── twitter.py
│   │   ├── github.py
│   │   ├── rss.py
│   │   └── lab_blogs.py
│   ├── ranking/
│   │   ├── __init__.py
│   │   ├── citation_analyzer.py
│   │   ├── social_graph.py
│   │   ├── pagerank.py
│   │   └── composite_scorer.py
│   ├── processing/
│   │   ├── __init__.py
│   │   ├── deduplication.py
│   │   ├── clustering.py
│   │   ├── relevance.py
│   │   └── summarizer.py
│   ├── storage/
│   │   ├── __init__.py
│   │   ├── database.py
│   │   └── models.py
│   └── delivery/
│       ├── __init__.py
│       ├── email.py
│       ├── web.py
│       └── api.py
├── data/
│   ├── seed_researchers.json
│   ├── lab_feeds.json
│   └── topic_keywords.json
├── tests/
│   └── ...
└── scripts/
    ├── bootstrap_researchers.py
    ├── build_social_graph.py
    └── run_daily_digest.py
```

## Required APIs and Services

### Essential APIs

| API | Purpose | Cost | Notes |
|-----|---------|------|-------|
| **Arxiv API** | Paper metadata & abstracts | Free | Rate limited, use `arxiv` Python package |
| **Semantic Scholar API** | Citations, h-index, paper details | Free tier available | Best for citation data |
| **Twitter/X API** | Tweets, follows, researcher activity | $100/mo (Basic) or $5000/mo (Pro) | Follow graph requires Pro for scale |
| **GitHub API** | Repository releases, activity | Free with auth | For tracking code releases |
| **Anthropic API** | Summarization via Claude | Pay per token | For generating digests |

### Recommended Additional APIs

| API | Purpose | Cost |
|-----|---------|------|
| **OpenAlex API** | Open citation data alternative | Free |
| **Hugging Face Hub API** | Model releases | Free |
| **NewsAPI** | AI news aggregation | Free tier available |

### Alternative Data Sources (No API needed)

- RSS feeds from lab blogs (OpenAI, Anthropic, DeepMind, Meta AI, Google AI)
- Papers With Code RSS
- Import AI newsletter archive
- The Batch (Andrew Ng's newsletter)

## Environment Variables

```bash
# .env.example
ANTHROPIC_API_KEY=sk-ant-...
TWITTER_BEARER_TOKEN=...
TWITTER_API_KEY=...
TWITTER_API_SECRET=...
SEMANTIC_SCHOLAR_API_KEY=...
GITHUB_TOKEN=ghp_...
DATABASE_URL=postgresql://...
SENDGRID_API_KEY=...  # For email delivery
```

## Development Commands

```bash
# Install dependencies
uv pip install -e ".[dev]"

# Run tests
pytest

# Build initial researcher database
python scripts/bootstrap_researchers.py

# Build/update social graph (run weekly)
python scripts/build_social_graph.py

# Generate daily digest
python scripts/run_daily_digest.py

# Start web UI
uvicorn src.delivery.web:app --reload
```

## Key Implementation Notes

### Twitter/X API Challenges

The Twitter API has become expensive and restrictive. Alternatives to consider:
1. **Nitter instances** - Scraping (against ToS, but some do it)
2. **Manual curation** - Start with a static list, update periodically
3. **Bluesky API** - Many AI researchers are on Bluesky (free API)
4. **Mastodon API** - Some researchers on Mastodon (free)

### Citation Data Strategy

Combine multiple sources for robustness:
1. Semantic Scholar (primary) - Best structured data
2. OpenAlex (backup) - Fully open
3. Google Scholar (scraping) - Most comprehensive but fragile

### Summarization Strategy

Use Claude API with structured prompts:
- Batch similar papers/tweets for efficiency
- Generate hierarchical summaries (TL;DR → detailed)
- Extract key claims, methods, results
- Identify connections between papers

### Handling Scale

For a personal tool, SQLite is sufficient. For production:
- PostgreSQL for relational data
- Redis for caching API responses
- Pinecone/Weaviate for embedding search

## Seed Researcher List Categories

Start with researchers from:
1. **Top Labs**: OpenAI, Anthropic, DeepMind, Meta AI, Google Brain
2. **Academia**: Stanford, Berkeley, MIT, CMU, Toronto, Mila
3. **Independent**: Notable independent researchers and bloggers
4. **Rising Stars**: Recently prolific authors on trending topics

## Weekly Maintenance Tasks

1. Update social graph (new follows, unfollows)
2. Recalculate RIS scores
3. Add newly discovered researchers
4. Prune inactive accounts
5. Update topic keywords based on trends

## Future Enhancements

- [ ] Slack/Discord bot delivery
- [ ] Personalized topic filtering
- [ ] "Explain like I'm X" summaries at different technical levels
- [ ] Trend detection and alerts for breakout papers
- [ ] Integration with Zotero/reference managers
- [ ] Mobile app with push notifications
