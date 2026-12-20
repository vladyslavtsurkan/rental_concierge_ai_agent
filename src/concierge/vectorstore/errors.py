import json

import httpx


class VectorStoreError(RuntimeError):
    """The vector store failed or cannot be used. The message never contains stored text."""


class QdrantUnavailableError(VectorStoreError):
    """Qdrant did not answer, or cannot be reached."""


class CollectionMismatchError(VectorStoreError):
    """An existing collection was built with other vectors than the settings ask for."""


class RequestRejectedError(VectorStoreError):
    """Qdrant answered, but refused the request."""


def qdrant_unavailable(error: BaseException, url: str, timeout: float) -> QdrantUnavailableError:
    """Name the real cause: a slow answer and an unreachable server need different actions.

    The qdrant client wraps the transport error; the original is in `source`.
    """
    cause = getattr(error, "source", error)
    if isinstance(cause, httpx.TimeoutException):
        return QdrantUnavailableError(
            f"Qdrant did not answer within {timeout:g} s ({type(cause).__name__}). "
            "The last request may or may not be stored. Run the command again: it is safe."
        )
    return QdrantUnavailableError(
        f"Qdrant is not reachable at {url} ({type(cause).__name__}). Is it running "
        "(docker compose up -d)?"
    )


def request_rejected(status_code: int, reason: str, content: bytes) -> RequestRejectedError:
    """The server's own error text, when it sends one, cut short."""
    try:
        detail = json.loads(content)["status"]["error"]
    except (ValueError, KeyError, TypeError):
        detail = reason
    return RequestRejectedError(
        f"Qdrant rejected a request (HTTP {status_code}): {str(detail)[:300]}"
    )
