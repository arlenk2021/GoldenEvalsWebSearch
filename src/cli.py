"""Unified CLI: pump -> verify -> split -> probe -> report -> snapshot."""
from __future__ import annotations

import click


@click.group()
def cli() -> None:
    """Golden Evals — web search queryset pipeline."""


@cli.command()
@click.option("--source", default="all", help="sec_edgar|fed_register|nvd_cve|github_releases|all")
@click.option("--limit", default=100, type=int)
@click.option("--days", default=2, type=int, help="look-back window in days")
def pump(source: str, limit: int, days: int) -> None:
    from .pump.main import run_sync
    run_sync(source=source, limit=limit, days=days)


@cli.command()
@click.option("--single-pass", is_flag=True, help="promote after one passing fetch (tests only)")
@click.option("--limit", default=None, type=int)
def verify(single_pass: bool, limit: int | None) -> None:
    from .verify.main import run_sync
    run_sync(single_pass=single_pass, limit=limit)


@cli.command()
def split() -> None:
    from .split.main import run
    run()


@cli.command()
def reslice() -> None:
    """Backfill/refresh slice tags on existing golden + split rows (no refetch)."""
    from .reslice import run
    run()


@cli.command()
@click.option("--split", "split_", default="public", help="public|holdout|all")
@click.option("--vendor", default="all", help="comma-separated vendor names or 'all'")
@click.option("--limit", default=None, type=int)
@click.option("--form", default="descriptive", help="descriptive|token_in_query")
@click.option("--source", default=None, help="filter to source(s), comma-separated")
@click.option("--reps", default=None, type=int, help="override repetitions per query")
def probe(split_: str, vendor: str, limit: int | None, form: str,
          source: str | None, reps: int | None) -> None:
    """web_search primitive: does a golden URL appear in the vendor's top-k for the query?"""
    from .probe.main import run_sync
    run_sync(split=split_, vendor=vendor, limit=limit, form=form, source=source, reps=reps)


@cli.command()
@click.option("-k", default=5, type=int)
@click.option("--primary", nargs=2, default=None, help="two vendor names for the primary pair")
def report(k: int, primary: tuple[str, str] | None) -> None:
    from .reporting.report import run
    run(k=k, primary=primary or None)


@cli.command()
@click.option("--split", "split_", default="public", help="public|holdout|all")
@click.option("--vendor", default="all",
              help="firecrawl|jina|exa|tavily|apify|brightdata|all")
@click.option("--limit", default=None, type=int)
@click.option("--reps", default=1, type=int)
@click.option("--source", default=None, help="filter to source(s), comma-separated")
def extract(split_: str, vendor: str, limit: int | None, reps: int, source: str | None) -> None:
    """web_extraction primitive: does the truth token survive each vendor's extraction?"""
    from .probe.extract.main import run_sync
    run_sync(split=split_, vendor=vendor, limit=limit, reps=reps, source=source)


@cli.command(name="extract-report")
def extract_report() -> None:
    from .probe.extract.report import run
    run()


@cli.command()
@click.option("--out", default="reports/snapshot-analysis.md")
def analyze(out: str) -> None:
    """Write a Data/Findings markdown report from the live run artifacts."""
    from .reporting.analysis import build
    build(out_path=out)


@cli.command()
@click.option("--primitive", default="extraction", help="extraction|search")
@click.option("--out", default="reports/slices.md")
def slices(primitive: str, out: str) -> None:
    """Per-slice leaderboards + a slice->winner matrix."""
    from .reporting.slices import build
    build(primitive=primitive, out_path=out)


@cli.command()
@click.option("--version", "version_", default="v1.0")
def snapshot(version_: str) -> None:
    from .snapshot import freeze
    freeze(version_)


@cli.command()
@click.option("--primitive", default="web_search", help="web_search (only supported primitive today)")
@click.option("--snapshot", "snapshot_id", required=True, help="target snapshot id, e.g. web_search-2026-q3-engine")
@click.option("--out", required=True, help="output path for the SITE-shaped contract JSON")
@click.option("--generated-at", default="2026-06-12", help="ISO date stamped on the contract")
def publish(primitive: str, snapshot_id: str, out: str, generated_at: str) -> None:
    """Layer-3 publish bridge: emit a SITE-shaped snapshot contract from results.jsonl."""
    from .publish import publish as run_publish
    run_publish(primitive=primitive, snapshot_id=snapshot_id, out_path=out, generated_at=generated_at)


if __name__ == "__main__":
    cli()
