"""Command line interface: parse arguments, call a service, print, set the exit code."""

from .app import app


def run() -> None:
    """Console-script entry point (`concierge`)."""
    app()


__all__ = ["app", "run"]
