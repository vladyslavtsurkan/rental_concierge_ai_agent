"""Turn on LangSmith tracing from .env / real environment variables.

Why this module exists: pydantic-settings reads `.env` into a Python object, but the
LangSmith SDK reads `os.environ`. Without an explicit export, tracing silently stays off.

Rules:
- Call `enable_tracing()` ONCE, before the first LangChain/LangSmith call. The SDK caches
  its env-var reads (`langsmith.utils.get_env_var` is an lru_cache), so a value that is
  missing at the first read stays missing.
- Real environment variables win over `.env` (12-factor; Docker/CI pass real env vars).
- Trade-off: exported secrets are visible to every library and subprocess in this process.
"""

import os

from concierge.settings import ConfigError, LangSmithConfig, get_settings

# The quickstart says these conflict with agent addressing, so we remove them.
_CONFLICTING_VARS = ("LANGSMITH_PROJECT", "LANGCHAIN_PROJECT", "LANGCHAIN_SESSION")


class TracingConfigError(ConfigError):
    """Tracing is on but misconfigured. The message never contains secret values."""


def enable_tracing() -> bool:
    """Export LangSmith settings to os.environ. Return True if tracing was enabled."""
    s = get_settings(LangSmithConfig)
    if not s.tracing:
        return False

    missing = [
        f"LANGSMITH_{name.upper()}"
        for name, value in (("api_key", s.api_key), ("agent_id", s.agent_id))
        if not value
    ]
    if missing:
        raise TracingConfigError(f"Tracing is on but missing: {', '.join(missing)}")

    exports = {
        "LANGSMITH_TRACING": "true",
        "LANGSMITH_API_KEY": s.api_key.get_secret_value(),  # type: ignore[union-attr]
        "LANGSMITH_AGENT_ID": s.agent_id,
        "LANGSMITH_AGENT_ENVIRONMENT": s.agent_environment,
    }
    if s.endpoint:
        exports["LANGSMITH_ENDPOINT"] = s.endpoint
    for key, value in exports.items():
        os.environ.setdefault(key, str(value))

    for key in _CONFLICTING_VARS:
        os.environ.pop(key, None)
    return True
