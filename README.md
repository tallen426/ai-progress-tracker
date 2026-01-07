# AI Progress Tracker

A daily digest tool that aggregates, filters, ranks, and summarizes AI research and developments from multiple sources. Uses a researcher influence scoring system to prioritize high-signal content.

## Features

- **Multi-source Collection**: Papers from Arxiv, tweets from AI researchers, GitHub releases, lab blogs, and RSS feeds
- **Researcher Influence Scoring (RIS)**: PageRank-based ranking combining citations, social graph, recency, and institutional affiliation
- **Content Clustering**: Groups related content (papers, tweets, discussions) together
- **AI Summarization**: Uses Claude API to generate paper summaries and daily digest highlights
- **CLI Interface**: Full-featured command-line tool for all operations

## Quick Start

### 1. Install Dependencies

```bash
# Using uv (recommended)
uv pip install -e ".[dev]"

# Or using pip
pip install -e ".[dev]"
```

### 2. Configure Environment

```bash
# Copy the example environment file
cp .env.example .env

# Edit .env and add your API keys
# Required: ANTHROPIC_API_KEY (for summarization)
# Optional: TWITTER_BEARER_TOKEN, SEMANTIC_SCHOLAR_API_KEY, GITHUB_TOKEN
```

### 3. Bootstrap Researcher Database

```bash
# Load seed researchers
python scripts/bootstrap_researchers.py

# Or using CLI
ai-tracker bootstrap data/seed_researchers.json
```

### 4. Run Daily Digest

```bash
# Collect content and generate digest
python scripts/run_daily_digest.py

# Or using CLI
ai-tracker collect --days 1
ai-tracker digest
```

## CLI Commands

```bash
# Show configuration status
ai-tracker config

# Collect content from all sources
ai-tracker collect --days 1

# Generate daily digest
ai-tracker digest --output digest.json

# List tracked researchers
ai-tracker researchers

# Calculate researcher influence scores
ai-tracker scores

# Build social follow graph (requires Twitter API)
ai-tracker graph

# View recent papers
ai-tracker papers

# Show database statistics
ai-tracker stats
```

## Project Structure

```
ai-progress-tracker/
├── src/
│   ├── collectors/      # Data source collectors
│   │   ├── arxiv.py     # Arxiv API integration
│   │   ├── twitter.py   # Twitter/X API integration
│   │   ├── github.py    # GitHub releases
│   │   ├── rss.py       # RSS feed parser
│   │   └── lab_blogs.py # Lab blog scraper
│   ├── ranking/         # Researcher ranking system
│   │   ├── citation_analyzer.py  # Semantic Scholar integration
│   │   ├── social_graph.py       # Follow graph builder
│   │   ├── pagerank.py           # PageRank implementation
│   │   └── composite_scorer.py   # RIS calculator
│   ├── processing/      # Content processing
│   │   ├── deduplication.py  # Duplicate detection
│   │   ├── clustering.py     # Content clustering
│   │   ├── relevance.py      # Relevance scoring
│   │   └── summarizer.py     # Claude API summarization
│   ├── storage/         # Database layer
│   │   ├── models.py    # Pydantic models
│   │   └── database.py  # SQLite operations
│   ├── delivery/        # Output generation
│   │   ├── cli.py       # Click CLI interface
│   │   └── json_output.py   # JSON digest generator
│   ├── config.py        # Configuration management
│   └── main.py          # Pipeline orchestration
├── data/
│   ├── seed_researchers.json  # Initial researcher list
│   ├── lab_feeds.json         # Lab blogs and RSS feeds
│   └── topic_keywords.json    # AI topic keywords
├── scripts/
│   ├── bootstrap_researchers.py  # Load seed data
│   ├── build_social_graph.py     # Build follow network
│   └── run_daily_digest.py       # Run daily pipeline
└── tests/
```

## Researcher Influence Score (RIS)

The RIS combines multiple signals to identify who to pay attention to:

```
RIS = w₁·Citation + w₂·Social + w₃·Recency + w₄·Institution + w₅·Activity

Default weights:
- Citation: 0.25 (h-index + recent citations)
- Social: 0.30 (PageRank on follow network)
- Recency: 0.20 (recent high-impact work)
- Institution: 0.15 (lab affiliation bonus)
- Activity: 0.10 (posting/publishing frequency)
```

## API Requirements

| API | Purpose | Required | Cost |
|-----|---------|----------|------|
| Anthropic | Summarization | Yes | Pay per token |
| Twitter/X | Tweets, social graph | No | $100+/month |
| Semantic Scholar | Citations | No | Free |
| GitHub | Releases | No | Free |

The tool works without Twitter API but with reduced functionality. Arxiv, RSS feeds, and lab blog scraping work without any API keys.

## Example Output

```json
{
  "date": "2025-01-07T00:00:00",
  "highlights_summary": "Today's developments include a new scaling law paper from Anthropic showing emergent capabilities at smaller scales...",
  "top_papers": [
    {
      "arxiv_id": "2501.00001",
      "title": "Emergent Capabilities at Scale",
      "authors": ["Author A", "Author B"],
      "relevance_score": 0.92
    }
  ],
  "notable_tweets": [...],
  "lab_updates": [...],
  "code_releases": [...]
}
```

## Configuration

Environment variables in `.env`:

```bash
# Required
ANTHROPIC_API_KEY=sk-ant-...

# Optional but recommended
TWITTER_BEARER_TOKEN=...
SEMANTIC_SCHOLAR_API_KEY=...
GITHUB_TOKEN=ghp_...

# Settings
DATABASE_PATH=data/ai_tracker.db
CLAUDE_MODEL=claude-sonnet-4-20250514
ARXIV_MAX_RESULTS=100
CONTENT_LOOKBACK_HOURS=24
```

## Development

```bash
# Run tests
pytest

# Type checking
mypy src/

# Linting
ruff check src/

# Format code
ruff format src/
```

## Scheduled Runs

For daily digests, set up a cron job:

```bash
# Run at 8 AM daily
0 8 * * * cd /path/to/ai-progress-tracker && python scripts/run_daily_digest.py

# Weekly full update (includes social graph)
0 9 * * 0 cd /path/to/ai-progress-tracker && python scripts/run_daily_digest.py --full
```

## License

MIT
