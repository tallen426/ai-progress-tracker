# AI Progress Tracker: Design Ideation & Recommendations

## Executive Summary

This document outlines the key design decisions, trade-offs, and recommendations for building an AI progress tracking tool. The core challenge is **signal-to-noise filtering** in a space with enormous volume but where quality varies dramatically.

---

## Part 1: The Ranking Problem

### Why Simple Citation Counts Don't Work

Citation counts favor:
- Older researchers (more time to accumulate)
- Foundational work (cited by all subsequent work)
- Survey papers (cited as references)

They miss:
- Emerging voices with breakthrough ideas
- Industry researchers who ship products but publish less
- Real-time developments and insights

### Proposed: Researcher Influence Score (RIS)

The RIS combines multiple signals to identify who you should pay attention to **right now**:

```
RIS = α₁·C + α₂·S + α₃·R + α₄·I + α₅·A

Where:
C = Citation score (normalized h-index + recent impact)
S = Social graph score (PageRank on follow network)
R = Recency score (recent high-impact work)
I = Institution score (lab affiliation bonus)
A = Activity score (posting/publishing frequency)
```

#### Suggested Weights (tune empirically)

| Component | Weight | Rationale |
|-----------|--------|-----------|
| Citation (C) | 0.25 | Important but not dominant |
| Social (S) | 0.30 | Strong signal for who's respected |
| Recency (R) | 0.20 | Rewards current contributors |
| Institution (I) | 0.15 | Lab affiliation correlates with impact |
| Activity (A) | 0.10 | Ensures we track active voices |

### Social Graph Analysis Deep Dive

The follow graph reveals implicit endorsements:

**Key Insight**: If 50 top AI researchers all follow the same person, that person is probably worth following even if they have few citations.

**Implementation Strategy**:
1. Start with seed list of ~100 known top researchers
2. Build follow graph among them (who follows whom)
3. Apply PageRank to find central nodes
4. Expand outward: researchers followed by many in the graph
5. Iterate: add high-PageRank discoveries, rebuild graph

**The "Hidden Gem" Discovery Algorithm**:
```
1. For each account followed by ≥3 seed researchers:
   - If not in current database, add as candidate
   - Score = sum of RIS scores of followers
2. Manually review top candidates monthly
3. Add confirmed researchers to seed list
```

### Handling Twitter/X API Costs

The Twitter API is expensive ($100/month for Basic, $5000/month for Pro). Alternatives:

**Option A: Bluesky First**
- Free API, growing AI community
- Many AI researchers have migrated
- Build the system here, add Twitter later

**Option B: Minimal Twitter + Manual**
- Use Basic tier for tweet collection only
- Build follow graph manually (or from public data)
- Update social graph monthly, not daily

**Option C: Proxy Signals**
- Use GitHub follows as proxy for social graph
- Use paper co-authorship networks
- Use conference attendance/talks

**Recommendation**: Start with Bluesky + Arxiv + Manual curation. Add Twitter only if/when you need it and can justify the cost.

---

## Part 2: Content Collection Strategy

### Source Priority Matrix

| Source | Signal Quality | Volume | Freshness | Implementation Effort |
|--------|---------------|--------|-----------|----------------------|
| Arxiv | High | High | Daily | Low (good API) |
| Lab Blogs | Very High | Low | Weekly | Medium (scraping) |
| Twitter/Bluesky | Variable | Very High | Real-time | Medium-High |
| GitHub Releases | High | Medium | As-needed | Low (good API) |
| Papers With Code | High | Medium | Daily | Low (RSS) |
| Newsletters | Curated | Low | Weekly | Low (RSS) |

### Recommended Collection Schedule

```
Every 6 hours:
  - Arxiv: New submissions in tracked categories
  - Twitter/Bluesky: Tweets from tracked accounts
  - GitHub: Releases from tracked repos

Daily:
  - Lab blogs: Check for new posts
  - Papers With Code: New trending papers
  - Semantic Scholar: Update citation counts

Weekly:
  - Social graph: Update follow relationships
  - RIS scores: Recalculate all rankings
  - Discover: Find new researchers to track
```

### Handling Arxiv Volume

cs.LG alone gets 100+ papers/day. Filtering strategy:

1. **First pass**: Author-based filtering
   - Papers by tracked researchers → High priority
   - Papers citing tracked researchers → Medium priority
   - Others → Low priority (keyword filter only)

2. **Second pass**: Content-based filtering
   - Embedding similarity to topic keywords
   - Presence of key terms (see topic_keywords in seed data)
   - Abstract quality heuristics (length, structure)

3. **Third pass**: Engagement-based (delayed)
   - Wait 24-48 hours
   - Check: tweets about paper, GitHub stars, citations
   - Boost papers getting attention

---

## Part 3: Content Processing Pipeline

### Deduplication Challenges

The same information appears in multiple forms:
- Paper posted to Arxiv
- Author tweets about it
- Others quote-tweet with commentary
- Blog post summarizes it
- Newsletter covers it

**Strategy: Create "Content Clusters"**

```
ContentCluster:
  - primary_content: The original (usually the paper)
  - related_content: [tweets, posts, summaries]
  - metadata:
      - first_seen: timestamp
      - total_engagement: aggregate metrics
      - key_voices: who discussed this
```

**Clustering Algorithm**:
1. Extract all Arxiv IDs, URLs, DOIs
2. Group content sharing the same identifiers
3. For content without explicit links, use embedding similarity
4. Threshold: cosine similarity > 0.85

### Relevance Scoring

Each content item gets a composite score:

```
RelevanceScore = (
    author_ris * 0.3 +
    engagement_score * 0.2 +
    topic_relevance * 0.25 +
    novelty_score * 0.15 +
    timeliness * 0.1
)

Where:
- author_ris: Researcher Influence Score of author(s)
- engagement_score: Normalized likes, RTs, citations
- topic_relevance: Embedding similarity to your interests
- novelty_score: Dissimilarity to recent content
- timeliness: Recency bonus (decays over time)
```

### Summarization Strategy

**For Papers**:
```
Prompt template:
"Summarize this AI research paper for an ML practitioner.

Paper: {title}
Abstract: {abstract}

Provide:
1. TL;DR (1-2 sentences)
2. Key contribution (what's new)
3. Method overview (how they did it)
4. Main results (quantitative if available)
5. Why it matters (implications)

Be concise and technical. Assume familiarity with ML concepts."
```

**For Tweet Threads/Discussions**:
```
"These tweets discuss {topic/paper}. Summarize the key points and any notable opinions or debates.

Tweets:
{formatted_tweets}

Provide:
1. Main points being made
2. Any disagreements or debates
3. Notable insights from specific researchers"
```

**Batching for Efficiency**:
- Group 5-10 similar papers, summarize together
- "Here are today's papers on {topic}. Provide a unified summary highlighting the most important ones."

---

## Part 4: Delivery Recommendations

### Daily Digest Structure

```
# AI Progress Digest - {date}

## 🎯 Today's Highlights
[3-5 sentence executive summary of the most important developments]

## 📄 Notable Papers ({count})
### Highest Impact
[Top 3 papers by relevance score, with summaries]

### By Topic
- **Language Models**: {brief list with links}
- **Reinforcement Learning**: {brief list}
- **Safety/Alignment**: {brief list}
...

## 💬 Community Discussion
[Notable tweets, threads, debates]

## 🚀 Lab Updates
[Any blog posts or announcements from major labs]

## 📦 Code Releases
[Notable GitHub releases, new models, tools]

## 📊 Stats
- Papers tracked: X
- Tweets analyzed: Y
- New researchers discovered: Z
```

### Personalization Ideas

Allow users to configure:
- Topic weights (more RL, less NLP, etc.)
- Researcher watchlist (always include these people)
- Delivery time and frequency
- Summary verbosity (TL;DR only vs. detailed)
- Format (email, RSS, JSON webhook)

---

## Part 5: Technical Architecture Recommendations

### Database Schema (Simplified)

```sql
-- Core entities
researchers (id, name, twitter_handle, semantic_scholar_id, ris_score, ...)
papers (id, arxiv_id, title, abstract, authors[], published_date, ...)
tweets (id, author_id, content, engagement_metrics, urls[], ...)
blog_posts (id, source, title, content, published_date, ...)

-- Relationships
researcher_follows (follower_id, followed_id, discovered_at)
paper_authors (paper_id, researcher_id, position)
content_clusters (id, primary_type, primary_id, created_at)
cluster_items (cluster_id, content_type, content_id)

-- Scores and rankings
daily_rankings (date, researcher_id, ris_score, rank)
content_scores (content_type, content_id, relevance_score, computed_at)

-- Generated content
summaries (content_type, content_id, summary_type, text, generated_at)
digests (date, content_json, generated_at)
```

### Caching Strategy

| Data | TTL | Storage |
|------|-----|---------|
| Arxiv paper metadata | 7 days | SQLite |
| Tweet content | 1 day | SQLite |
| Semantic Scholar citations | 7 days | SQLite |
| Follow graph | 7 days | SQLite + JSON backup |
| Generated summaries | Forever | SQLite |
| RIS scores | 1 day | Memory/Redis |
| Embeddings | Forever | SQLite + numpy files |

### Error Handling Philosophy

1. **Graceful degradation**: If Twitter API is down, still generate digest from other sources
2. **Retry with backoff**: All API calls should retry 3x with exponential backoff
3. **Stale data fallback**: If fresh data unavailable, use cached data and note staleness
4. **Alert on failures**: Log and optionally email when critical pipelines fail

---

## Part 6: Getting Started Checklist

### Week 1: Foundation
- [ ] Set up project structure
- [ ] Implement Arxiv collector (most reliable)
- [ ] Create database schema
- [ ] Build basic paper filtering by keywords

### Week 2: Ranking System
- [ ] Implement Semantic Scholar client
- [ ] Load seed researchers, fetch their metrics
- [ ] Implement basic RIS scoring (citations only)
- [ ] Test: can we identify "important" papers by author?

### Week 3: Social Layer
- [ ] Choose social platform (Bluesky recommended)
- [ ] Implement social graph collector
- [ ] Implement PageRank scoring
- [ ] Add social component to RIS

### Week 4: Processing Pipeline
- [ ] Implement embedding-based clustering
- [ ] Build content relevance scoring
- [ ] Create summarization prompts
- [ ] Test end-to-end: input → ranked, summarized output

### Week 5: Delivery
- [ ] Build email digest generator
- [ ] Create simple web UI for browsing
- [ ] Set up scheduled runs (cron or similar)
- [ ] Dogfood: use it yourself for a week

### Week 6+: Iterate
- [ ] Tune weights based on what you actually find useful
- [ ] Add missing sources
- [ ] Expand researcher list
- [ ] Add personalization features

---

## Appendix: API Quick Reference

### Arxiv API
- Endpoint: `http://export.arxiv.org/api/query`
- Auth: None required
- Rate limit: ~3 requests/second
- Python package: `arxiv`

### Semantic Scholar API
- Endpoint: `https://api.semanticscholar.org/graph/v1/`
- Auth: API key recommended (higher limits)
- Rate limit: 100/5min without key, 1000/5min with key
- Python package: `semanticscholar`

### Bluesky API
- Endpoint: `https://bsky.social/xrpc/`
- Auth: App password
- Rate limit: Generous (5000 actions/hour)
- Python package: `atproto`

### Twitter API v2
- Endpoint: `https://api.twitter.com/2/`
- Auth: OAuth 2.0 Bearer token
- Rate limits: Vary by endpoint and tier
- Python package: `tweepy`

### Anthropic API
- Endpoint: `https://api.anthropic.com/v1/messages`
- Auth: API key
- Rate limits: Vary by plan
- Python package: `anthropic`

### OpenAlex API (Alternative to Semantic Scholar)
- Endpoint: `https://api.openalex.org/`
- Auth: None required (optional for higher limits)
- Rate limit: 10/second unauthenticated
- Fully open citation data
