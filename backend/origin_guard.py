"""Turn away browser requests that come from other websites.

CORS headers only stop a page from reading a response. They don't apply to
WebSockets, and simple POSTs still run, so the Origin header is checked here.
"""
import ipaddress
from urllib.parse import urlsplit


def is_local_origin(origin: str) -> bool:
    """True for pages served from this machine or the local network."""
    try:
        host = urlsplit(origin).hostname or ""
    except ValueError:
        return False
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_private
    except ValueError:
        return False


class OriginGuard:
    """ASGI middleware. Requests without an Origin (curl, scripts) are allowed."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] in ("http", "websocket"):
            origin = dict(scope["headers"]).get(b"origin")
            if origin is not None and not is_local_origin(origin.decode("latin-1")):
                await self._reject(scope, send)
                return
        await self.app(scope, receive, send)

    @staticmethod
    async def _reject(scope, send):
        if scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": 1008})
            return
        await send({"type": "http.response.start", "status": 403,
                    "headers": [(b"content-type", b"application/json")]})
        await send({"type": "http.response.body", "body": b'{"error": "origin not allowed"}'})
