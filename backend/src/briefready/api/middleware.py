from __future__ import annotations

from starlette.datastructures import MutableHeaders
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from briefready.config import Settings

CSP_HEADER_VALUE = (
    "default-src 'self'; "
    "script-src 'self' 'wasm-unsafe-eval' https://challenges.cloudflare.com; "
    "frame-src https://challenges.cloudflare.com; "
    "style-src 'self' 'unsafe-inline'; "
    "font-src 'self'; "
    "img-src 'self' data: blob:; "
    "connect-src 'self' data: https://challenges.cloudflare.com; "
    "frame-ancestors 'none'; "
    "base-uri 'self'; "
    "object-src 'none'"
)


class SecurityHeadersAndSizeLimitMiddleware:
    """Pure ASGI middleware for strict security headers, no-store on API, and 64 KB body limit."""

    def __init__(self, app: ASGIApp, settings: Settings) -> None:
        self.app = app
        self._settings = settings

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        method: str = scope.get("method", "")
        path: str = scope.get("path", "")
        raw_headers = {k.lower(): v for k, v in scope.get("headers", [])}

        # Enforce body size limit before passing control downstream (pure ASGI replay avoids hang)
        body_to_replay: bytes | None = None
        if method in {"POST", "PUT", "PATCH"}:
            cl_raw = raw_headers.get(b"content-length")
            if cl_raw is not None:
                try:
                    if int(cl_raw.decode("latin1")) > self._settings.max_body_bytes:
                        resp = JSONResponse(
                            status_code=413,
                            content={
                                "code": "payload_too_large",
                                "message": "Request body exceeds the 64 KB limit.",
                            },
                        )
                        await resp(scope, receive, self._wrap_send(send, path))
                        return
                except ValueError:
                    resp = JSONResponse(
                        status_code=400,
                        content={
                            "code": "bad_request",
                            "message": "Invalid Content-Length header.",
                        },
                    )
                    await resp(scope, receive, self._wrap_send(send, path))
                    return

            chunks: list[bytes] = []
            total = 0
            while True:
                msg = await receive()
                if msg["type"] == "http.disconnect":
                    return
                chunk = msg.get("body", b"")
                total += len(chunk)
                if total > self._settings.max_body_bytes:
                    resp = JSONResponse(
                        status_code=413,
                        content={
                            "code": "payload_too_large",
                            "message": "Request body exceeds the 64 KB limit.",
                        },
                    )
                    await resp(scope, receive, self._wrap_send(send, path))
                    return
                chunks.append(chunk)
                if not msg.get("more_body", False):
                    break
            body_to_replay = b"".join(chunks)

        async def replay_receive() -> Message:
            nonlocal body_to_replay
            if body_to_replay is not None:
                data = body_to_replay
                body_to_replay = None
                return {"type": "http.request", "body": data, "more_body": False}
            return await receive()

        effective_receive = replay_receive if body_to_replay is not None else receive
        await self.app(scope, effective_receive, self._wrap_send(send, path))

    def _wrap_send(self, send: Send, path: str) -> Send:
        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers["Content-Security-Policy"] = CSP_HEADER_VALUE
                headers["X-Content-Type-Options"] = "nosniff"
                headers["Referrer-Policy"] = "no-referrer"
                headers["X-Frame-Options"] = "DENY"
                headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
                if self._settings.cookie_secure:
                    headers["Strict-Transport-Security"] = "max-age=63072000; includeSubDomains"
                if path.startswith("/api/"):
                    headers["Cache-Control"] = "no-store"
            await send(message)

        return send_with_headers
