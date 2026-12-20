import typer

from .index import index
from .ingest import ingest
from .smoke import smoke_llm

# show_locals=False: Typer's pretty tracebacks print local variables, which can hold secrets.
app = typer.Typer(
    help="Rental Concierge CLI", no_args_is_help=True, pretty_exceptions_show_locals=False
)


@app.callback()
def main() -> None:
    """Rental Concierge CLI."""  # callback keeps subcommand mode with a single command


app.command()(ingest)
app.command()(smoke_llm)
app.command()(index)
