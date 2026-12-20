import httpx
from qdrant_client.http.exceptions import ResponseHandlingException

from concierge.vectorstore import QdrantUnavailableError, RequestRejectedError
from concierge.vectorstore.errors import qdrant_unavailable, request_rejected

URL = "http://localhost:6333"


def test_a_timeout_is_not_reported_as_unreachable():
    wrapped = ResponseHandlingException(httpx.ReadTimeout("slow"))  # how the client reports it
    error = qdrant_unavailable(wrapped, URL, 120)
    assert isinstance(error, QdrantUnavailableError)
    assert "did not answer within 120 s" in str(error) and "ReadTimeout" in str(error)
    assert "not reachable" not in str(error)


def test_a_refused_connection_is_unreachable():
    wrapped = ResponseHandlingException(httpx.ConnectError("refused"))
    message = str(qdrant_unavailable(wrapped, URL, 120))
    assert URL in message and "ConnectError" in message and "did not answer" not in message


def test_a_bare_transport_error_is_named_too():
    assert "ConnectTimeout" in str(qdrant_unavailable(httpx.ConnectTimeout("x"), URL, 5))


def test_a_rejected_request_shows_the_servers_reason():
    body = b'{"status":{"error":"JSON payload (33637911 bytes) is larger than allowed"}}'
    error = request_rejected(400, "Bad Request", body)
    assert isinstance(error, RequestRejectedError)
    assert "HTTP 400" in str(error) and "larger than allowed" in str(error)


def test_a_rejected_request_without_json_falls_back_to_the_reason():
    assert "Bad Gateway" in str(request_rejected(502, "Bad Gateway", b"<html>"))
    assert len(str(request_rejected(400, "x", b'{"status":{"error":"' + b"e" * 999 + b'"}}'))) < 400
