"""Command-line interface for AI Progress Tracker."""

import asyncio
import json
import logging
from datetime import datetime
from pathlib import Path

import click
from rich.console import Console
from rich.logging import RichHandler
from rich.panel import Panel
from rich.progress import Progress, SpinnerColumn, TextColumn
from rich.table import Table

from ..config import get_data_dir, get_settings
from ..storage.database import Database, get_database

console = Console()


def setup_logging(level: str = "INFO") -> None:
    """Configure logging with rich handler."""
    logging.basicConfig(
        level=level,
        format="%(message)s",
        handlers=[RichHandler(console=console, show_time=False)],
    )


@click.group()
@click.option("--verbose", "-v", is_flag=True, help="Enable verbose output")
@click.pass_context
def cli(ctx: click.Context, verbose: bool) -> None:
    """AI Progress Tracker - Daily digest for AI research and developments."""
    ctx.ensure_object(dict)
    ctx.obj["verbose"] = verbose
    setup_logging("DEBUG" if verbose else "INFO")


@cli.command()
@click.option("--days", "-d", default=1, help="Days to look back")
@click.option("--output", "-o", type=click.Path(), help="Output JSON file")
@click.pass_context
def collect(ctx: click.Context, days: int, output: str | None) -> None:
    """Collect content from all sources."""
    from ..collectors import (
        ArxivCollector,
        GitHubCollector,
        LabBlogCollector,
        RSSCollector,
        TwitterCollector,
    )

    async def run_collection():
        db = get_database()
        results = {"papers": 0, "tweets": 0, "blogs": 0, "rss": 0, "releases": 0}

        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            console=console,
        ) as progress:
            # Arxiv
            task = progress.add_task("Collecting papers from Arxiv...", total=None)
            try:
                arxiv = ArxivCollector()
                papers = await arxiv.collect(days_back=days)
                for paper in papers:
                    db.upsert_paper(paper)
                results["papers"] = len(papers)
                progress.update(task, description=f"[green]Collected {len(papers)} papers")
            except Exception as e:
                progress.update(task, description=f"[red]Arxiv error: {e}")

            # Twitter
            task = progress.add_task("Collecting tweets...", total=None)
            try:
                twitter = TwitterCollector()
                if await twitter.is_available():
                    researchers = db.get_all_researchers()
                    handles = [r.twitter_handle for r in researchers if r.twitter_handle]
                    tweets = await twitter.collect(usernames=handles[:50], hours_back=days * 24)
                    for tweet in tweets:
                        db.upsert_tweet(tweet)
                    results["tweets"] = len(tweets)
                    progress.update(task, description=f"[green]Collected {len(tweets)} tweets")
                else:
                    progress.update(task, description="[yellow]Twitter API not configured")
            except Exception as e:
                progress.update(task, description=f"[red]Twitter error: {e}")

            # RSS
            task = progress.add_task("Collecting RSS feeds...", total=None)
            try:
                rss = RSSCollector()
                items = await rss.collect(days_back=days)
                for item in items:
                    db.upsert_rss_item(item)
                results["rss"] = len(items)
                await rss.close()
                progress.update(task, description=f"[green]Collected {len(items)} RSS items")
            except Exception as e:
                progress.update(task, description=f"[red]RSS error: {e}")

            # Lab blogs
            task = progress.add_task("Scraping lab blogs...", total=None)
            try:
                blogs = LabBlogCollector()
                posts = await blogs.collect(days_back=days)
                for post in posts:
                    db.upsert_blog_post(post)
                results["blogs"] = len(posts)
                await blogs.close()
                progress.update(task, description=f"[green]Collected {len(posts)} blog posts")
            except Exception as e:
                progress.update(task, description=f"[red]Blog error: {e}")

            # GitHub
            task = progress.add_task("Checking GitHub releases...", total=None)
            try:
                github = GitHubCollector()
                releases = await github.collect(days_back=days)
                for release in releases:
                    db.upsert_github_release(release)
                results["releases"] = len(releases)
                await github.close()
                progress.update(task, description=f"[green]Collected {len(releases)} releases")
            except Exception as e:
                progress.update(task, description=f"[red]GitHub error: {e}")

        # Show summary
        console.print()
        console.print(Panel(
            f"[bold]Collection Complete[/bold]\n\n"
            f"Papers: {results['papers']}\n"
            f"Tweets: {results['tweets']}\n"
            f"RSS Items: {results['rss']}\n"
            f"Blog Posts: {results['blogs']}\n"
            f"GitHub Releases: {results['releases']}",
            title="Summary",
        ))

        if output:
            with open(output, "w") as f:
                json.dump(results, f, indent=2)
            console.print(f"\nResults saved to {output}")

    asyncio.run(run_collection())


@cli.command()
@click.option("--output", "-o", type=click.Path(), help="Output JSON file")
@click.pass_context
def digest(ctx: click.Context, output: str | None) -> None:
    """Generate daily digest."""
    from .json_output import JSONDigestGenerator

    async def run_digest():
        db = get_database()
        generator = JSONDigestGenerator(db)

        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            console=console,
        ) as progress:
            task = progress.add_task("Generating digest...", total=None)

            digest_data = await generator.generate()
            progress.update(task, description="[green]Digest generated")

        # Display summary
        console.print()
        console.print(Panel(
            digest_data.get("highlights_summary", "No summary available"),
            title=f"AI Progress Digest - {datetime.now().strftime('%Y-%m-%d')}",
        ))

        # Top papers table
        if digest_data.get("top_papers"):
            table = Table(title="Top Papers")
            table.add_column("Title", style="cyan")
            table.add_column("Score", justify="right")

            for paper in digest_data["top_papers"][:5]:
                table.add_row(
                    paper["title"][:60] + "..." if len(paper["title"]) > 60 else paper["title"],
                    f"{paper.get('relevance_score', 0):.2f}",
                )
            console.print(table)

        # Save output
        output_path = output or f"digest_{datetime.now().strftime('%Y%m%d')}.json"
        with open(output_path, "w") as f:
            json.dump(digest_data, f, indent=2, default=str)
        console.print(f"\nFull digest saved to {output_path}")

        await generator.close()

    asyncio.run(run_digest())


@cli.command()
@click.pass_context
def researchers(ctx: click.Context) -> None:
    """List tracked researchers."""
    db = get_database()
    researchers = db.get_all_researchers()

    table = Table(title="Tracked Researchers")
    table.add_column("Name", style="cyan")
    table.add_column("Twitter", style="green")
    table.add_column("Category")
    table.add_column("RIS Score", justify="right")

    for r in researchers[:30]:
        table.add_row(
            r.name,
            f"@{r.twitter_handle}" if r.twitter_handle else "-",
            r.category or "-",
            f"{r.ris_score:.3f}" if r.ris_score else "-",
        )

    console.print(table)
    console.print(f"\nTotal: {len(researchers)} researchers")


@cli.command()
@click.pass_context
def scores(ctx: click.Context) -> None:
    """Calculate and update researcher influence scores."""
    from ..ranking import CompositeScorer

    async def run_scoring():
        db = get_database()
        scorer = CompositeScorer(db)

        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            console=console,
        ) as progress:
            task = progress.add_task("Calculating scores...", total=None)

            results = await scorer.calculate_all_scores()
            progress.update(task, description=f"[green]Scored {len(results)} researchers")

        # Show top researchers
        table = Table(title="Top Researchers by RIS")
        table.add_column("Rank", justify="right")
        table.add_column("Name", style="cyan")
        table.add_column("RIS", justify="right")
        table.add_column("Citation", justify="right")
        table.add_column("Social", justify="right")
        table.add_column("h-index", justify="right")

        for i, score in enumerate(results[:20], 1):
            table.add_row(
                str(i),
                score.researcher_name,
                f"{score.total_score:.3f}",
                f"{score.citation_score:.2f}",
                f"{score.social_score:.2f}",
                str(score.h_index or "-"),
            )

        console.print(table)
        await scorer.close()

    asyncio.run(run_scoring())


@cli.command()
@click.pass_context
def stats(ctx: click.Context) -> None:
    """Show database statistics."""
    db = get_database()
    stats = db.get_stats()

    table = Table(title="Database Statistics")
    table.add_column("Table", style="cyan")
    table.add_column("Count", justify="right")

    for table_name, count in stats.items():
        table.add_row(table_name.replace("_", " ").title(), str(count))

    console.print(table)


@cli.command()
@click.argument("seed_file", type=click.Path(exists=True))
@click.pass_context
def bootstrap(ctx: click.Context, seed_file: str) -> None:
    """Bootstrap researcher database from seed file."""
    db = get_database()

    with open(seed_file) as f:
        data = json.load(f)

    count = 0
    for category in data.get("researchers", []):
        cat_name = category.get("category", "unknown")
        for person in category.get("people", []):
            from ..storage.models import Researcher
            researcher = Researcher(
                name=person.get("name", ""),
                twitter_handle=person.get("twitter"),
                semantic_scholar_id=person.get("semantic_scholar_id"),
                category=cat_name,
            )
            db.upsert_researcher(researcher)
            count += 1

    console.print(f"[green]Bootstrapped {count} researchers from {seed_file}")


@cli.command()
@click.pass_context
def graph(ctx: click.Context) -> None:
    """Build social follow graph."""
    from ..ranking import SocialGraphBuilder

    async def run_graph():
        db = get_database()
        builder = SocialGraphBuilder(db)

        if not await builder.is_available():
            console.print("[yellow]Twitter API not configured - cannot build social graph")
            return

        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            console=console,
        ) as progress:
            task = progress.add_task("Building social graph...", total=None)

            count = await builder.build_graph()
            progress.update(task, description=f"[green]Added {count} follow relationships")

        # Show stats
        stats = builder.get_graph_stats()
        console.print(Panel(
            f"Total edges: {stats['total_edges']}\n"
            f"Researchers with follows: {stats['researchers_with_follows']}\n"
            f"Avg follows per user: {stats['avg_follows_per_user']:.1f}",
            title="Social Graph Statistics",
        ))

    asyncio.run(run_graph())


@cli.command()
@click.pass_context
def papers(ctx: click.Context) -> None:
    """List recent papers."""
    db = get_database()
    papers = db.get_recent_papers(days=7, limit=20)

    table = Table(title="Recent Papers")
    table.add_column("Title", style="cyan", max_width=50)
    table.add_column("Authors")
    table.add_column("Score", justify="right")

    for paper in papers:
        authors = ", ".join(paper.authors[:2])
        if len(paper.authors) > 2:
            authors += f" +{len(paper.authors) - 2}"
        table.add_row(
            paper.title[:50] + "..." if len(paper.title) > 50 else paper.title,
            authors[:30],
            f"{paper.relevance_score:.2f}",
        )

    console.print(table)


@cli.command()
@click.pass_context
def config(ctx: click.Context) -> None:
    """Show current configuration."""
    settings = get_settings()

    table = Table(title="Configuration")
    table.add_column("Setting", style="cyan")
    table.add_column("Status")

    table.add_row("Anthropic API", "[green]Configured" if settings.has_anthropic_credentials else "[red]Not set")
    table.add_row("Twitter API", "[green]Configured" if settings.has_twitter_credentials else "[red]Not set")
    table.add_row("GitHub API", "[green]Configured" if settings.has_github_credentials else "[yellow]Optional")
    table.add_row("Semantic Scholar", "[green]Configured" if settings.has_semantic_scholar_credentials else "[yellow]Optional")
    table.add_row("Database", settings.database_path)
    table.add_row("Claude Model", settings.claude_model)

    console.print(table)


if __name__ == "__main__":
    cli()
