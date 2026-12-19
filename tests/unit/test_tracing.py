import os

import pytest
from langsmith.utils import get_env_var, tracing_is_enabled

from concierge.settings import ConfigError
from concierge.tracing import enable_tracing

SECRET = "lsv2_pt_SECRET_for_tests"


def _tracing_env(monkeypatch, **extra):
    monkeypatch.setenv("LANGSMITH_TRACING", "true")
    monkeypatch.setenv("LANGSMITH_API_KEY", SECRET)
    for name, value in extra.items():
        monkeypatch.setenv(name, value)


def test_tracing_is_off_by_default():
    assert enable_tracing() is False
    assert "LANGSMITH_API_KEY" not in os.environ


def test_missing_agent_id_is_a_clear_error_without_the_secret(monkeypatch):
    _tracing_env(monkeypatch)

    with pytest.raises(ConfigError) as info:
        enable_tracing()

    assert "LANGSMITH_AGENT_ID" in str(info.value)
    assert SECRET not in str(info.value)


def test_missing_api_key_is_a_clear_error(monkeypatch):
    monkeypatch.setenv("LANGSMITH_TRACING", "true")
    monkeypatch.setenv("LANGSMITH_AGENT_ID", "agent-1")

    with pytest.raises(ConfigError) as info:
        enable_tracing()

    assert "LANGSMITH_API_KEY" in str(info.value)


def test_invalid_environment_names_the_variable(monkeypatch):
    _tracing_env(monkeypatch, LANGSMITH_AGENT_ID="a", LANGSMITH_AGENT_ENVIRONMENT="prod-ish")

    with pytest.raises(ConfigError) as info:
        enable_tracing()

    assert "LANGSMITH_AGENT_ENVIRONMENT" in str(info.value)


def test_enabled_tracing_is_visible_to_the_sdk(monkeypatch):
    _tracing_env(monkeypatch, LANGSMITH_AGENT_ID="agent-1")

    assert enable_tracing() is True
    assert get_env_var("AGENT_ID") == "agent-1"
    assert os.environ["LANGSMITH_AGENT_ENVIRONMENT"] == "local"
    assert tracing_is_enabled()


def test_endpoint_is_exported_for_non_us_accounts(monkeypatch):
    _tracing_env(
        monkeypatch,
        LANGSMITH_AGENT_ID="agent-1",
        LANGSMITH_ENDPOINT="https://eu.api.smith.langchain.com",
    )

    enable_tracing()

    assert os.environ["LANGSMITH_ENDPOINT"] == "https://eu.api.smith.langchain.com"


def test_conflicting_project_variables_are_removed(monkeypatch):
    _tracing_env(monkeypatch, LANGSMITH_AGENT_ID="agent-1", LANGCHAIN_PROJECT="old")
    monkeypatch.setenv("LANGSMITH_PROJECT", "old")

    enable_tracing()

    assert "LANGCHAIN_PROJECT" not in os.environ
    assert "LANGSMITH_PROJECT" not in os.environ
