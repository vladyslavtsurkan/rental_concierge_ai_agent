"""SmokeLLMService on its own, without the CLI. The model is a fake: no network, no cost."""

import pytest
from langchain_core.messages import AIMessage

from concierge.services import llm_smoke
from concierge.services.llm_smoke import (
    OutputTruncatedError,
    SmokeLLMService,
    TracingDisabledError,
)

TWO_BLOCK_REPLY = AIMessage(
    content=[{"type": "text", "text": "Hi"}, {"type": "text", "text": " there"}],
    usage_metadata={
        "input_tokens": 8,
        "output_tokens": 5,
        "total_tokens": 13,
        "output_token_details": {"reasoning": 2},
    },
)


@pytest.fixture
def fake(monkeypatch, fake_chat_model):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    monkeypatch.setattr(fake_chat_model, "reply", TWO_BLOCK_REPLY)
    return fake_chat_model


def test_run_returns_text_usage_and_a_priced_cost(fake):
    result = SmokeLLMService().run("say hi")

    assert result.text == "Hi there"  # the text blocks are joined
    assert result.run_id == "N/A"  # no LangSmith run is collected under the fake model
    usage = result.usage
    assert (usage.input_tokens, usage.output_tokens, usage.total_tokens) == (8, 5, 13)
    assert usage.reasoning_tokens == 2
    assert usage.cost_usd > 0


def test_timeout_and_retries_are_options_with_the_original_defaults(fake):
    SmokeLLMService().run("x")
    assert (fake.built_with["timeout"], fake.built_with["max_retries"]) == (30.0, 2)

    SmokeLLMService(timeout=5.0, max_retries=0).run("x")
    assert (fake.built_with["timeout"], fake.built_with["max_retries"]) == (5.0, 0)


def test_no_usage_metadata_gives_none(fake, monkeypatch):
    monkeypatch.setattr(fake, "reply", AIMessage(content=[{"type": "text", "text": "Hi"}]))
    result = SmokeLLMService().run("x")
    assert result.text == "Hi"
    assert result.usage is None


def test_creating_the_service_needs_no_api_key():
    SmokeLLMService()  # the model is built in run(), so a missing key fails only the call


def test_tracing_off_refuses_before_building_a_model(fake, monkeypatch):
    monkeypatch.setattr(llm_smoke, "enable_tracing", lambda: False)
    with pytest.raises(TracingDisabledError, match="Tracing is not available"):
        SmokeLLMService().run("x")
    assert fake.built_with == {}  # no model, so no tokens are spent without a trace


INCOMPLETE_REPLY = AIMessage(
    content=[{"type": "reasoning", "summary": []}],  # all the budget went to reasoning: no text
    response_metadata={
        "status": "incomplete",
        "incomplete_details": {"reason": "max_output_tokens"},
    },
    usage_metadata={
        "input_tokens": 8,
        "output_tokens": 16,
        "total_tokens": 24,
        "output_token_details": {"reasoning": 16},
    },
)


def test_the_output_limit_is_an_option_with_a_default(fake):
    SmokeLLMService().run("x")
    assert fake.built_with["max_tokens"] == 1000

    SmokeLLMService(max_output_tokens=50).run("x")
    assert fake.built_with["max_tokens"] == 50


def test_a_response_cut_at_the_limit_is_an_error_not_an_empty_answer(fake, monkeypatch):
    monkeypatch.setattr(fake, "reply", INCOMPLETE_REPLY)
    with pytest.raises(OutputTruncatedError, match="output limit of 1000 tokens"):
        SmokeLLMService().run("x")


def test_an_unknown_model_has_no_cost_but_still_reports_tokens(fake, monkeypatch):
    reply = TWO_BLOCK_REPLY.model_copy(
        update={"response_metadata": {"model_name": "no-such-model"}}
    )
    monkeypatch.setattr(fake, "reply", reply)
    usage = SmokeLLMService().run("x").usage
    assert usage.cost_usd is None
    assert usage.total_tokens == 13


def test_a_free_call_is_a_zero_cost_not_an_unknown_one(fake, monkeypatch):
    free = AIMessage(
        content=[{"type": "text", "text": "Hi"}],
        usage_metadata={"input_tokens": 0, "output_tokens": 0, "total_tokens": 0},
    )
    monkeypatch.setattr(fake, "reply", free)
    assert SmokeLLMService().run("x").usage.cost_usd == 0
