"""HTTP access boundary for the optional interactive API documentation."""

from __future__ import annotations

import re
from ipaddress import ip_address

from fastapi import Request

_DOCS_ROOTS = ("/docs", "/redoc", "/openapi.json", "/docs-assets")
_LOOPBACK_HOST = re.compile(r"(?:localhost|127\.0\.0\.1|\[::1\])(?::(?P<port>[0-9]{1,5}))?", re.I)
_PROXY_HEADERS = frozenset({"forwarded", "x-real-ip", "cf-connecting-ip", "true-client-ip"})


def is_api_docs_path(request: Request) -> bool:
    """Use the same request path boundary as routing, including proxy root_path."""
    path = request.scope["path"]
    root_path = request.scope.get("root_path", "")
    if root_path and path.startswith(root_path.rstrip("/") + "/"):
        path = path[len(root_path.rstrip("/")) :]
    return any(path == root or path.startswith(root + "/") for root in _DOCS_ROOTS)


def is_direct_loopback(request: Request) -> bool:
    """Require a direct local peer, exact local Host and no forwarding evidence."""
    try:
        local_peer = bool(request.client and ip_address(request.client.host).is_loopback)
    except (TypeError, ValueError):
        local_peer = False
    host_headers = request.headers.getlist("host")
    host_match = _LOOPBACK_HOST.fullmatch(host_headers[0]) if len(host_headers) == 1 else None
    port = host_match.group("port") if host_match else None
    local_host = bool(host_match and (port is None or 1 <= int(port) <= 65535))
    forwarded = any(
        name in _PROXY_HEADERS or name.startswith("x-forwarded-") for name in request.headers
    )
    return local_peer and local_host and not forwarded
