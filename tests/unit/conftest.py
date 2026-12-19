"""Fixtures for tests that need nothing outside the process: no Postgres, no network."""

import pytest
from langchain_core.messages import AIMessage

from concierge.services import llm_smoke

DEFAULT_REPLY = AIMessage(
    content=[{"type": "text", "text": "Hi!"}],  # Responses API shape: a list of blocks
    usage_metadata={
        "input_tokens": 8,
        "output_tokens": 5,
        "total_tokens": 13,
        "output_token_details": {"reasoning": 0},
    },
)


class FakeChatModel:
    """Stands in for ChatOpenAI: records how it was built, never touches the network."""

    built_with: dict = {}
    reply: AIMessage = DEFAULT_REPLY

    def __init__(self, **kwargs):
        type(self).built_with = kwargs

    def invoke(self, prompt):
        return type(self).reply


@pytest.fixture
def fake_chat_model(monkeypatch):
    """Replace ChatOpenAI and tracing in `llm_smoke`. Set `.reply` to change what the model says."""
    monkeypatch.setattr(llm_smoke, "ChatOpenAI", FakeChatModel)
    monkeypatch.setattr(llm_smoke, "enable_tracing", lambda: True)  # tracing has its own tests
    monkeypatch.setattr(FakeChatModel, "built_with", {})
    monkeypatch.setattr(FakeChatModel, "reply", DEFAULT_REPLY)
    return FakeChatModel
