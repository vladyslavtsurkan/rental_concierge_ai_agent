"""SmokeLLMService on its own, without the CLI. The model is a fake: no network, no cost."""

import pytest
from langchain_core.messages import AIMessage

from concierge.services import llm_smoke
from concierge.services.llm_smoke import SmokeLLMService, TracingDisabledError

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
