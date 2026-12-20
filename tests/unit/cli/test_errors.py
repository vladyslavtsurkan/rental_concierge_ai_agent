"""Expected failures become a short message and an exit code. Unexpected ones are not hidden."""

import httpx
import openai
import pytest
import typer
from pydantic import ValidationError

from concierge.cli.errors import describe_error, handle_errors
from concierge.db.errors import DatabaseUnavailableError
from concierge.schemas import IngestRequest
from concierge.services.ingestion import IngestError
from concierge.services.llm_smoke import OutputTruncatedError, TracingDisabledError
from concierge.settings import ConfigError

REQUEST = httpx.Request("POST", "https://api.openai.test/v1/responses")


def status_error(cls, status):
    return cls("boom-detail", response=httpx.Response(status, request=REQUEST), body=None)


@pytest.mark.parametrize(
    ("error", "code", "text"),
    [
        (ConfigError("Missing or invalid settings: OPENAI_API_KEY"), 2, "OPENAI_API_KEY"),
        (IngestError("listings: too many rejects"), 1, "Ingest failed: listings"),
        (DatabaseUnavailableError("localhost", 5432), 1, "localhost:5432"),
        (TracingDisabledError("Tracing is not available"), 1, "Tracing is not available"),
        (OutputTruncatedError("stopped at the output limit"), 1, "output limit"),
        (status_error(openai.AuthenticationError, 401), 1, "authentication failed"),
        (status_error(openai.PermissionDeniedError, 403), 1, "permission denied"),
        (status_error(openai.RateLimitError, 429), 1, "rate limit or quota"),
        (status_error(openai.BadRequestError, 400), 1, "Invalid request to OpenAI"),
        (status_error(openai.InternalServerError, 500), 1, "HTTP 500"),
        (openai.APITimeoutError(request=REQUEST), 1, "timed out"),  # before APIConnectionError
        (openai.APIConnectionError(request=REQUEST), 1, "Could not connect"),
        (openai.OpenAIError("odd"), 1, "Unexpected OpenAI error"),
    ],
)
def test_expected_errors_map_to_a_message_and_code(error, code, text):
    message, exit_code = describe_error(error)
    assert exit_code == code
    assert text in message


def test_invalid_options_print_field_names_and_never_the_value():
    with pytest.raises(ValidationError) as caught:
        IngestRequest(snapshots=["sk-secret-looking-value"])
    message, code = describe_error(caught.value)
    assert code == 2
    assert message.startswith("Invalid options: snapshots:")
    assert "sk-secret-looking-value" not in message


def test_unexpected_errors_are_not_described():
    assert describe_error(KeyError("bug")) is None


def test_handle_errors_exits_with_the_mapped_code_and_message(capsys):
    @handle_errors
    def command() -> None:
        raise IngestError("nope")

    with pytest.raises(typer.Exit) as caught:
        command()
    assert caught.value.exit_code == 1
    assert "Ingest failed: nope" in capsys.readouterr().err


def test_handle_errors_lets_bugs_through():
    @handle_errors
    def command() -> None:
        raise KeyError("bug")

    with pytest.raises(KeyError):
        command()


def test_handle_errors_keeps_the_signature_for_typer():
    @handle_errors
    def command(prompt: str, count: int = 1) -> None: ...

    import inspect

    assert list(inspect.signature(command).parameters) == ["prompt", "count"]
