import pytest

from concierge.settings import ConfigError, ModelConfig, PostgresConfig, get_settings

SECRET = "sk-test-SECRET-value-123"


def _leaks(*texts: str) -> list[int]:
    """Indexes of texts that contain the secret. Asserting on this list, not on the text,
    keeps the secret out of pytest's failure output."""
    return [i for i, text in enumerate(texts) if SECRET in text]


def test_secret_is_not_in_repr_or_str(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", SECRET)
    cfg = get_settings(ModelConfig)

    assert cfg.api_key.get_secret_value() == SECRET  # the value really was loaded
    assert not _leaks(repr(cfg), str(cfg), repr(cfg.api_key), str(cfg.api_key))


def test_postgres_password_is_not_in_repr(monkeypatch):
    monkeypatch.setenv("POSTGRES_USER", "u")
    monkeypatch.setenv("POSTGRES_PASSWORD", SECRET)
    monkeypatch.setenv("POSTGRES_DB", "d")
    cfg = get_settings(PostgresConfig)

    assert not _leaks(repr(cfg), str(cfg))


def test_missing_key_error_names_the_variable_only():
    with pytest.raises(ConfigError) as info:
        get_settings(ModelConfig)

    assert "OPENAI_API_KEY" in str(info.value)


def test_invalid_value_is_not_echoed(monkeypatch):
    monkeypatch.setenv("POSTGRES_USER", "u")
    monkeypatch.setenv("POSTGRES_PASSWORD", "p")
    monkeypatch.setenv("POSTGRES_DB", "d")
    monkeypatch.setenv("POSTGRES_PORT", "not-a-number-" + SECRET)

    with pytest.raises(ConfigError) as info:
        get_settings(PostgresConfig)

    assert "POSTGRES_PORT" in str(info.value)
    assert not _leaks(str(info.value))
    assert info.value.__cause__ is None  # `from None`: pydantic's error text is dropped
    assert info.value.__suppress_context__


def test_groups_are_independent(monkeypatch):
    """OpenAI settings must load even when every Postgres variable is missing."""
    monkeypatch.setenv("OPENAI_API_KEY", SECRET)

    assert get_settings(ModelConfig).api_key.get_secret_value() == SECRET
    with pytest.raises(ConfigError):
        get_settings(PostgresConfig)


def test_settings_are_cached_until_cleared(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "first")
    first = get_settings(ModelConfig)
    monkeypatch.setenv("OPENAI_API_KEY", "second")

    assert get_settings(ModelConfig) is first  # cached: the env change is not seen
    get_settings.cache_clear()
    assert get_settings(ModelConfig).api_key.get_secret_value() == "second"


def test_real_env_beats_dotenv_file(monkeypatch, tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text("OPENAI_API_KEY=from-file\n")
    monkeypatch.setitem(ModelConfig.model_config, "env_file", env_file)

    assert get_settings(ModelConfig).api_key.get_secret_value() == "from-file"

    get_settings.cache_clear()
    monkeypatch.setenv("OPENAI_API_KEY", "from-env")
    assert get_settings(ModelConfig).api_key.get_secret_value() == "from-env"
