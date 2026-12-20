from typing import Annotated

import typer

from concierge.schemas import IndexRequest, IndexTarget, TargetReport
from concierge.services.indexing import IndexService

from .errors import handle_errors
from .runner import run_with_database


def _show(report: TargetReport) -> None:
    cost = "unknown" if report.cost_usd is None else f"${report.cost_usd:.4f}"
    verb = "would" if report.dry_run else "did"
    typer.echo(
        f"== {report.collection}: {report.chunks:,} chunks, {report.unchanged:,} unchanged, "
        f"{report.skipped_rows:,} source rows with no text"
    )
    typer.echo(
        f"  embeddings ({verb}): cache hits {report.cache_hits:,}, new {report.new_embeddings:,}, "
        f"tokens {report.tokens:,}, cost {cost}"
    )
    typer.echo(
        f"  points ({verb}): upsert {report.upserted:,}, payload update "
        f"{report.payload_updated:,}, delete {report.deleted:,}"
    )
    if report.deletes_skipped:
        typer.echo(f"  {report.deletes_skipped:,} stale points kept: --limit never deletes")


@handle_errors
def index(
    target: Annotated[IndexTarget, typer.Option(help="Which collection to sync.")] = (
        IndexTarget.ALL
    ),
    limit: Annotated[
        int | None,
        typer.Option(help="Only the first N listings of the latest snapshot and their reviews."),
    ] = None,
    dry_run: Annotated[
        bool, typer.Option("--dry-run", help="Count chunks, tokens and cost; call no API.")
    ] = False,
) -> None:
    """Sync listings and reviews from Postgres into Qdrant (dense + BM25 vectors).

    Safe to run again: only new or changed texts are embedded.
    """
    request = IndexRequest(target=target, limit=limit, dry_run=dry_run)
    run_with_database(IndexService().run, request, on_done=_show)
