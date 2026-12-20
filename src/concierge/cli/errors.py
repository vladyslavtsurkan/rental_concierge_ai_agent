"""One place that turns exceptions into a short message and an exit code.

Commands are wrapped with `@handle_errors`, so an expected failure never prints a traceback
(a traceback can show settings and request details). Unexpected exceptions are NOT caught here.
Exit codes: 2 = wrong usage or configuration, 1 = the operation failed.
"""

import functools
from collections.abc import Callable
from typing import Any

import openai
import typer
from pydantic import ValidationError

from concierge.db.errors import DatabaseUnavailableError
from concierge.services.indexing import IndexingError
from concierge.services.ingestion import IngestError
from concierge.services.llm_smoke import OutputTruncatedError, TracingDisabledError
from concierge.settings import ConfigError
from concierge.vectorstore import VectorStoreError


def _invalid_options(exc: ValidationError) -> str:
    # Field name and message only: `exc` text and `input` can echo values we don't want printed.
    problems = [
        f"{'.'.join(str(p) for p in err['loc'])}: {err['msg'].removeprefix('Value error, ')}"
        for err in exc.errors(include_input=False, include_url=False)
    ]
    return "Invalid options: " + "; ".join(problems)


# Order matters: the first match wins, so subclasses come before their parents
# (APITimeoutError before APIConnectionError, the specific OpenAI errors before OpenAIError).
_RULES: list[tuple[type[BaseException], Callable[[Any], str], int]] = [
    (ConfigError, lambda e: f"Configuration error: {e}", 2),
    (ValidationError, _invalid_options, 2),
    (IngestError, lambda e: f"Ingest failed: {e}", 1),
    (IndexingError, lambda e: f"Indexing failed: {e}", 1),
    (VectorStoreError, lambda e: f"Vector store error: {e}", 1),
    (DatabaseUnavailableError, str, 1),
    (TracingDisabledError, str, 1),
    (OutputTruncatedError, str, 1),
    (openai.AuthenticationError, lambda e: "OpenAI authentication failed. Check your API key.", 1),
    (
        openai.PermissionDeniedError,
        lambda e: f"OpenAI permission denied (check model/org access): {e.message}",
        1,
    ),
    (
        openai.RateLimitError,
        lambda e: f"OpenAI rate limit or quota exceeded: {e.message}",
        1,
    ),
    (
        openai.BadRequestError,
        lambda e: f"Invalid request to OpenAI (check model/parameters): {e.message}",
        1,
    ),
    (openai.APITimeoutError, lambda e: "OpenAI request timed out.", 1),
    (
        openai.APIConnectionError,
        lambda e: "Could not connect to OpenAI. Check your network.",
        1,
    ),
    (
        openai.APIStatusError,
        lambda e: f"OpenAI API error (HTTP {e.status_code}): {e.message}",
        1,
    ),
    (openai.OpenAIError, lambda e: f"Unexpected OpenAI error: {e}", 1),
]


def describe_error(exc: BaseException) -> tuple[str, int] | None:
    """(message, exit code) for an expected error, or None for anything else."""
    for error_type, message, code in _RULES:
        if isinstance(exc, error_type):
            return message(exc), code
    return None


def handle_errors[**P, R](command: Callable[P, R]) -> Callable[P, R]:
    @functools.wraps(command)  # keeps the signature, so Typer still sees the options
    def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
        try:
            return command(*args, **kwargs)
        except Exception as exc:
            described = describe_error(exc)
            if described is None:
                raise
            message, code = described
            typer.secho(message, fg=typer.colors.RED, err=True)
            raise typer.Exit(code=code) from None

    return wrapper
