"""Request-body cap tests, including streams without Content-Length."""

from __future__ import annotations

import json
from typing import Any

import pytest

from app.core.request_limits import MAX_REQUEST_BODY_BYTES, RequestBodyLimitMiddleware
from app.main import app


def _scope(headers: list[tuple[bytes, bytes]]) -> dict[str, Any]:
    return {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.3"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": "/upload",
        "raw_path": b"/upload",
        "query_string": b"",
        "root_path": "",
        "headers": headers,
        "server": ("test", 80),
        "client": ("test", 12345),
    }


@pytest.mark.asyncio
async def test_content_length_over_limit_is_rejected_before_route() -> None:
    async def downstream(*_args: Any) -> None:
        pytest.fail("downstream application must not run for an oversized declared body")

    async def receive() -> dict[str, Any]:
        pytest.fail("middleware should reject before reading the body")

    messages: list[dict[str, Any]] = []

    async def send(message: dict[str, Any]) -> None:
        messages.append(message)

    middleware = RequestBodyLimitMiddleware(downstream, max_bytes=4)
    await middleware(_scope([(b"content-length", b"5")]), receive, send)

    assert messages[0]["status"] == 413
    payload = json.loads(messages[1]["body"])
    assert payload["detail"] == "Request body exceeds the maximum allowed size of 4 bytes."


@pytest.mark.asyncio
async def test_conflicting_content_length_headers_are_rejected() -> None:
    async def downstream(*_args: Any) -> None:
        pytest.fail("downstream application must not run with conflicting lengths")

    async def receive() -> dict[str, Any]:
        pytest.fail("middleware should reject before reading the body")

    messages: list[dict[str, Any]] = []

    async def send(message: dict[str, Any]) -> None:
        messages.append(message)

    middleware = RequestBodyLimitMiddleware(downstream, max_bytes=10)
    await middleware(_scope([(b"content-length", b"4"), (b"content-length", b"5")]), receive, send)

    assert messages[0]["status"] == 400
    payload = json.loads(messages[1]["body"])
    assert payload["detail"] == "Invalid Content-Length header."


@pytest.mark.asyncio
async def test_streamed_body_without_content_length_is_counted_and_rejected() -> None:
    incoming = [
        {"type": "http.request", "body": b"123", "more_body": True},
        {"type": "http.request", "body": b"45", "more_body": False},
    ]

    async def receive() -> dict[str, Any]:
        return incoming.pop(0)

    async def downstream(scope: dict[str, Any], wrapped_receive: Any, send: Any) -> None:
        while True:
            message = await wrapped_receive()
            if message["type"] != "http.request" or not message.get("more_body", False):
                break
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"accepted", "more_body": False})

    messages: list[dict[str, Any]] = []

    async def send(message: dict[str, Any]) -> None:
        messages.append(message)

    middleware = RequestBodyLimitMiddleware(downstream, max_bytes=4)
    await middleware(_scope([(b"content-type", b"application/octet-stream")]), receive, send)

    assert messages[0]["status"] == 413
    payload = json.loads(messages[1]["body"])
    assert payload["detail"] == "Request body exceeds the maximum allowed size of 4 bytes."


def test_fastapi_app_registers_the_100_mib_request_cap() -> None:
    assert MAX_REQUEST_BODY_BYTES == 100 * 1024 * 1024
    assert any(
        item.cls is RequestBodyLimitMiddleware
        and item.kwargs.get("max_bytes") == MAX_REQUEST_BODY_BYTES
        for item in app.user_middleware
    )
