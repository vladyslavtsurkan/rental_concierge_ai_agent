"""Typed settings: one small group per concern, built lazily.

Design:
- Nothing is read at import time. A command asks for the groups it needs with
  `get_settings(SomeConfig)`, so `concierge --help` or `ingest` never need an OpenAI key.
- Each group reads its own env prefix (POSTGRES_*, OPENAI_*, ...), so a missing variable
  fails only the command that needs it.
- `.env` is found relative to the repo root, not the current directory. A missing file is fine:
  real environment variables (Docker, CI) always take priority over it.
- Errors name the variables only. pydantic's own error text can echo input values.
"""

from functools import cache
from pathlib import Path
from typing import Literal
from urllib.parse import quote

from pydantic import Field, SecretStr, ValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict

ENV_FILE = Path(__file__).resolve().parents[2] / ".env"


class ConfigError(RuntimeError):
    """Settings are missing or invalid. The message never contains secret values."""


class BaseConfig(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore", env_file=ENV_FILE)


class PostgresConfig(BaseConfig):
    model_config = SettingsConfigDict(env_prefix="POSTGRES_")

    user: str
    password: SecretStr
    db: str
    host: str = "localhost"
    port: int = 5432

    @property
    def url(self) -> SecretStr:
        """SQLAlchemy URL for the psycopg driver. Secret: it holds the password."""
        user, password, db = (
            quote(part, safe="") for part in (self.user, self.password.get_secret_value(), self.db)
        )
        return SecretStr(f"postgresql+psycopg://{user}:{password}@{self.host}:{self.port}/{db}")


class QdrantConfig(BaseConfig):
    model_config = SettingsConfigDict(env_prefix="QDRANT_")

    host: str = "localhost"
    http_port: int = 6333
    grpc_port: int = 6334

    @property
    def url(self) -> str:
        return f"http://{self.host}:{self.http_port}"


class LangSmithConfig(BaseConfig):
    model_config = SettingsConfigDict(env_prefix="LANGSMITH_")

    tracing: bool = False
    api_key: SecretStr | None = None
    agent_id: str | None = None
    agent_environment: Literal["local", "development", "staging", "production"] = "local"
    endpoint: str | None = None  # only for non-US regions


class EmbeddingConfig(BaseConfig):
    model_config = SettingsConfigDict(env_prefix="EMBEDDING_")

    model: str = "text-embedding-3-small"
    dim: int = Field(default=1536, gt=0)


class ModelConfig(BaseConfig):
    model_config = SettingsConfigDict(env_prefix="OPENAI_")

    api_key: SecretStr


@cache
def get_settings[T: BaseConfig](cls: type[T]) -> T:
    """Build a settings group once, on first use. Tests: `get_settings.cache_clear()`."""
    try:
        return cls()
    except ValidationError as exc:
        prefix = cls.model_config.get("env_prefix", "")
        names = ", ".join(f"{prefix}{err['loc'][0]}".upper() for err in exc.errors())
        raise ConfigError(f"Missing or invalid settings: {names}") from None
