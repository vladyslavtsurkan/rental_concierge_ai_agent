"""Test isolation shared by every test, and the `integration` mark.

Three things hold state between tests, and all three are reset here:
1. `get_settings` caches settings objects (functools.cache).
2. `enable_tracing()` writes to os.environ directly, so monkeypatch does not undo it.
3. The LangSmith SDK caches env-var reads (`get_env_var` is an lru_cache).
Also: the real `.env` must never be read, or tests depend on the developer's machine.

Layout: `unit/` needs nothing outside the process. `integration/` needs the docker compose
Postgres; its conftest holds the database fixtures. Everything under `integration/` is marked
`integration` automatically (see below), so `pytest -m "not integration"` skips it.
"""

import os
from pathlib import Path

import pytest
from langsmith.utils import get_env_var

from concierge.settings import BaseConfig, get_settings

_CONFIG_PREFIXES = ("LANGSMITH_", "LANGCHAIN_", "OPENAI_", "POSTGRES_", "QDRANT_", "EMBEDDING_")
_TRACING_PREFIXES = ("LANGSMITH_", "LANGCHAIN_")
_INTEGRATION_DIR = Path(__file__).parent / "integration"


@pytest.hookimpl(tryfirst=True)  # before `-m` deselects items
def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    for item in items:
        if _INTEGRATION_DIR in item.path.parents:
            item.add_marker(pytest.mark.integration)


@pytest.fixture(scope="session")
def anyio_backend() -> str:
    return "asyncio"  # trio is not installed; without this anyio would try both backends


@pytest.fixture(autouse=True)
def isolated_config(monkeypatch: pytest.MonkeyPatch):
    for key in [k for k in os.environ if k.startswith(_CONFIG_PREFIXES)]:
        monkeypatch.delenv(key)
    # each group copied env_file into its own model_config, so patch every subclass
    for cls in BaseConfig.__subclasses__():
        monkeypatch.setitem(cls.model_config, "env_file", None)
    get_settings.cache_clear()
    get_env_var.cache_clear()
    yield
    for key in [k for k in os.environ if k.startswith(_TRACING_PREFIXES)]:
        del os.environ[key]  # exported by enable_tracing(), unknown to monkeypatch
    get_settings.cache_clear()
    get_env_var.cache_clear()
