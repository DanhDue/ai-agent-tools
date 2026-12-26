"""Which requests the two local dashboards answer: the tasks dashboard and the quota dashboard.

Both servers listen on 127.0.0.1 without a login, and some of their requests start programs. Every page in
the browser of the user can send requests to 127.0.0.1, so a server tells its own pages from the others by the
headers that a browser sets and a page cannot change:

- `Host` names this machine. A web site can let its own name point to 127.0.0.1; the browser then treats the
  dashboard as a part of that site.
- `Origin`, when it is there, is a page of one of the two dashboards. `null` is refused, because a page of any
  site can send it.
- `Sec-Fetch-Site` says for a request without `Origin`, such as an image or a link, that it comes from the page
  itself or from the user. This counts only for `/api/`: a link may open the page.

A program that sends none of these headers is answered. It runs with the rights of the user already.
"""

from __future__ import annotations

import http.server
import urllib.parse

_THIS_MACHINE = ("127.0.0.1", "localhost", "::1")
# The first port of each dashboard is 8765 or 8766, and each tries the next nine when it is taken.
_DASHBOARD_PORTS = range(8765, 8776)
_MAX_UNREAD = 1 << 16


def _port_here(url: str) -> int | None:
    """The port of `url` when its host is this machine, 80 when it names none; None for another host or a broken one."""
    try:
        parts = urllib.parse.urlsplit(url)
        port = parts.port
    except ValueError:
        return None
    if parts.hostname not in _THIS_MACHINE:
        return None
    return 80 if port is None else port


class LocalRequestGuard(http.server.BaseHTTPRequestHandler):
    """A request handler that refuses the requests of foreign web pages before any `do_*` method runs."""

    def _dashboard_origin(self) -> str | None:
        """The `Origin` of the request when it is a page of a dashboard, else None."""
        headers = getattr(self, "headers", None)
        origin = headers.get("Origin") if headers is not None else None
        if not origin or not origin.startswith("http://"):
            return None
        port = _port_here(origin)
        if port is None:
            return None
        address = self.server.server_address
        own = isinstance(address, tuple) and port == address[1]
        return origin if own or port in _DASHBOARD_PORTS else None

    def _is_foreign(self) -> bool:
        host = self.headers.get("Host")
        if host is not None and _port_here(f"//{host}") is None:
            return True
        if self.headers.get("Origin") is not None:
            return self._dashboard_origin() is None
        if not urllib.parse.urlparse(self.path).path.startswith("/api/"):
            return False
        return self.headers.get("Sec-Fetch-Site", "none") not in ("none", "same-origin")

    def parse_request(self) -> bool:
        if not super().parse_request():
            return False
        if not self._is_foreign():
            return True
        # An unread body resets the connection, and the caller would not see the answer.
        length = self.headers.get("Content-Length", "")
        if length.isdecimal():
            self.rfile.read(min(int(length), _MAX_UNREAD))
        self.send_error(403, "This page may not use the dashboard")
        return False

    def send_cors_header(self) -> None:
        """Let the page of a dashboard read the answer, and no other page."""
        origin = self._dashboard_origin()
        if origin is not None:
            self.send_header("Access-Control-Allow-Origin", origin)
        self.send_header("Vary", "Origin")
