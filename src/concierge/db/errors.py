"""Database errors that callers can handle without importing the driver."""


class DatabaseUnavailableError(RuntimeError):
    """Postgres cannot be reached. The message names host and port, never credentials."""

    def __init__(self, host: str | None, port: int | None) -> None:
        self.host, self.port = host, port
        super().__init__(
            f"Cannot reach Postgres at {host}:{port}. Is `docker compose up -d` running?"
        )
