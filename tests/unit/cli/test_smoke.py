"""`concierge smoke-llm` through the CLI, with a fake model (see unit/conftest.py)."""

import sys

import pytest
from langchain_core.messages import AIMessage
from pydantic import SecretStr
from typer.testing import CliRunner

from concierge import cli
from concierge.constants import AGENT_EFFORT_LEVEL, AGENT_MODEL
from concierge.services import llm_smoke

runner = CliRunner()


def test_smoke_llm_prints_answer_and_tokens(monkeypatch, fake_chat_model):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")

    result = runner.invoke(cli.app, ["smoke-llm", "--prompt", "say hi"])

    assert result.exit_code == 0
    assert "Hi!" in result.output
    assert "Input: 8" in result.output
    assert "Output: 5" in result.output
    assert "Total: 13" in result.output
    assert "Cost: $" in result.output
    assert "RUN ID" in result.output


def test_smoke_llm_uses_the_configured_model_and_a_secret_key(monkeypatch, fake_chat_model):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")

    runner.invoke(cli.app, ["smoke-llm", "--prompt", "x"])

    assert fake_chat_model.built_with["model"] == AGENT_MODEL
    assert fake_chat_model.built_with["reasoning_effort"] == AGENT_EFFORT_LEVEL
    assert isinstance(fake_chat_model.built_with["api_key"], SecretStr)  # never a plain str


def test_smoke_llm_requires_a_prompt(monkeypatch, fake_chat_model):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")

    result = runner.invoke(cli.app, ["smoke-llm"])

    assert result.exit_code == 2  # usage error


def test_missing_openai_key_is_a_short_message_not_a_traceback(
    monkeypatch, capsys, fake_chat_model
):
    monkeypatch.setattr(sys, "argv", ["concierge", "smoke-llm", "--prompt", "x"])

    with pytest.raises(SystemExit) as info:
        cli.run()

    err = capsys.readouterr().err
    assert info.value.code == 2
    assert "OPENAI_API_KEY" in err
    assert "Traceback" not in err
    assert fake_chat_model.built_with == {}  # failed before any model was built


def test_smoke_llm_fails_clearly_when_tracing_is_off(monkeypatch, fake_chat_model):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    monkeypatch.setattr(llm_smoke, "enable_tracing", lambda: False)

    result = runner.invoke(cli.app, ["smoke-llm", "--prompt", "x"])

    assert result.exit_code == 1
    assert "racing" in result.output
    assert fake_chat_model.built_with == {}  # no model, so no tokens spent without a trace


def test_smoke_llm_survives_a_response_without_usage(monkeypatch, fake_chat_model):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    monkeypatch.setattr(
        fake_chat_model,
        "invoke",
        lambda self, prompt: AIMessage(content=[{"type": "text", "text": "Hi!"}]),
    )

    result = runner.invoke(cli.app, ["smoke-llm", "--prompt", "x"])

    assert result.exit_code == 0
    assert "Hi!" in result.output


def test_a_response_cut_at_the_output_limit_is_a_short_error(monkeypatch, fake_chat_model):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    cut = AIMessage(
        content=[{"type": "reasoning", "summary": []}],
        response_metadata={"status": "incomplete"},
    )
    monkeypatch.setattr(fake_chat_model, "reply", cut)

    result = runner.invoke(cli.app, ["smoke-llm", "--prompt", "say hi"])

    assert result.exit_code == 1
    assert "output limit" in result.output
    assert "Traceback" not in result.output


def test_the_cost_is_printed_in_plain_decimals_or_as_unknown(monkeypatch, fake_chat_model):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    result = runner.invoke(cli.app, ["smoke-llm", "--prompt", "say hi"])
    assert "Cost: $0.0000" in result.output
    assert "e-" not in result.output

    unknown = AIMessage(
        content=[{"type": "text", "text": "Hi"}],
        response_metadata={"model_name": "no-such-model"},
        usage_metadata={"input_tokens": 1, "output_tokens": 1, "total_tokens": 2},
    )
    monkeypatch.setattr(fake_chat_model, "reply", unknown)
    result = runner.invoke(cli.app, ["smoke-llm", "--prompt", "say hi"])
    assert result.exit_code == 0
    assert "Cost: unknown" in result.output
