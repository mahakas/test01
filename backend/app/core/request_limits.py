"""Streaming-safe request body limits for the API."""

from __future__ import annotations

import json
from typing import Any

MAX_REQUEST_BODY_BYTES = 100 * 1024 * 1024


def _limit_label(max_bytes: int) -> str:
    mib = 1024 * 1024
    if max_bytes % mib == 0:
        return f"{max_bytes // mib} MiB"
    return f"{max_bytes} bytes"


class RequestBodyLimitMiddleware:
    """Reject bodies over ``max_bytes`` without buffering request payloads.

    ``Content-Length`` requests are rejected before route parsing. Requests
    without a declared length (including streamed/chunked uploads) are counted
    as the downstream ASGI app reads them. An over-limit request is terminated
    and any parser error response is replaced with a consistent HTTP 413.
    """

    def __init__(self, app: Any, max_bytes: int = MAX_REQUEST_BODY_BYTES) -> None:
        if max_bytes < 1:
            raise ValueError("max_bytes must be positive")
        self.app = app
        self.max_bytes = max_bytes
        self.detail = f"Request body exceeds the maximum allowed size of {_limit_label(max_bytes)}."
        self.error_body = json.dumps({"detail": self.detail}).encode("utf-8")

    async def _send_json(self, send: Any, status_code: int, body: bytes) -> None:
        await send(
            {
                "type": "http.response.start",
                "status": status_code,
                "headers": [
                    (b"content-type", b"application/json; charset=utf-8"),
                    (b"content-length", str(len(body)).encode("ascii")),
                ],
            }
        )
        await send({"type": "http.response.body", "body": body, "more_body": False})

    async def _send_413(self, send: Any) -> None:
        await self._send_json(send, 413, self.error_body)

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return

        content_lengths = [
            value for key, value in scope.get("headers", []) if key.lower() == b"content-length"
        ]
        if content_lengths:
            try:
                declared_lengths = [int(value) for value in content_lengths]
            except (TypeError, ValueError):
                body = b'{"detail":"Invalid Content-Length header."}'
                await self._send_json(send, 400, body)
                return
            if any(length < 0 for length in declared_lengths) or len(set(declared_lengths)) != 1:
                body = b'{"detail":"Invalid Content-Length header."}'
                await self._send_json(send, 400, body)
                return
            declared_length = declared_lengths[0]
            if declared_length > self.max_bytes:
                await self._send_413(send)
                return

        received_bytes = 0
        exceeded = False
        response_overridden = False

        async def limited_receive() -> dict[str, Any]:
            nonlocal received_bytes, exceeded
            message = await receive()
            if message.get("type") == "http.request":
                if exceeded:
                    return {"type": "http.request", "body": b"", "more_body": False}
                received_bytes += len(message.get("body", b""))
                if received_bytes > self.max_bytes:
                    exceeded = True
                    # End parsing immediately. The response wrapper below replaces
                    # the resulting incomplete-body error with the intended 413.
                    return {"type": "http.request", "body": b"", "more_body": False}
            return message

        async def limited_send(message: dict[str, Any]) -> None:
            nonlocal response_overridden
            if response_overridden:
                return
            if message.get("type") == "http.response.start" and exceeded:
                response_overridden = True
                await self._send_413(send)
                return
            await send(message)

        await self.app(scope, limited_receive, limited_send)
        if exceeded and not response_overridden:
            # Covers downstream apps that return without starting a response.
            await self._send_413(send)
