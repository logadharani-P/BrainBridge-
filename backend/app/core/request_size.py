"""Absolute HTTP request body size limit middleware."""

from __future__ import annotations

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.errors import RequestTooLargeError


async def _empty_receive() -> Message:
    return {"type": "http.request", "body": b"", "more_body": False}


class RequestSizeLimitMiddleware:
    """Reject request bodies above the configured absolute cap.

    A Content-Length header is checked before the body is read; chunked or
    missing-length requests are counted while the ASGI app consumes them and
    rejected with the same safe error envelope. This complements (does not
    replace) per-route upload validation and Pydantic field limits.
    """

    def __init__(self, app: ASGIApp, *, max_bytes: int) -> None:
        self.app = app
        self.max_bytes = max_bytes

    async def _reject(self, scope: Scope, send: Send, request_id: str | None) -> None:
        response = JSONResponse(
            status_code=413,
            content={
                "error": {
                    "code": RequestTooLargeError.code,
                    "message": RequestTooLargeError.message,
                    "request_id": request_id,
                }
            },
        )
        if request_id:
            response.headers["X-Request-ID"] = request_id
        await response(scope, _empty_receive, send)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request_id = (scope.get("state") or {}).get("request_id")
        headers = {key.lower(): value for key, value in scope.get("headers", [])}
        raw_length = headers.get(b"content-length")
        if raw_length is not None:
            try:
                if int(raw_length) > self.max_bytes:
                    await self._reject(scope, send, request_id)
                    return
            except ValueError:
                pass

        received = 0

        async def limited_receive() -> Message:
            nonlocal received
            message = await receive()
            if message.get("type") == "http.request":
                received += len(message.get("body", b""))
                if received > self.max_bytes:
                    raise RequestTooLargeError()
            return message

        await self.app(scope, limited_receive, send)
