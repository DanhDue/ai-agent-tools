"""Which requests the two local dashboards answer: the tasks dashboard and the quota dashboard.

Both servers listen on 127.0.0.1 without a login, and some of their requests start programs. Every page in
the browser of the user can send requests to 127.0.0.1, so a server tells its own page from the others by the
headers that a browser sets and a page cannot change:

- `Host` names this machine. A web site can let its own name point to 127.0.0.1; the browser then treats the
  dashboard as a part of that site.
- `Origin`, when it is there, is the address that the request goes to. No other page is trusted, not even one
  of this machine: any program can serve a page on a local port.
- `Sec-Fetch-Site` says for a request without `Origin`, such as an image or a link, that it comes from the page
  itself or from the user. This counts only for `/api/`: a link may open the page.

Every answer says which pages may show it in a frame, because a click in a hidden frame comes from the own page.

A program that sends none of these headers is answered. It runs with the rights of the user already.
"""

from __future__ import annotations

import http.server
import urllib.parse

_THIS_MACHINE = ("127.0.0.1", "localhost", "::1")
_MAX_UNREAD = 1 << 16


def _names_this_machine(host: str) -> bool:
    try:
        return urllib.parse.urlsplit(f"//{host}").hostname in _THIS_MACHINE
    except ValueError:
        return False


class LocalRequestGuard(http.server.BaseHTTPRequestHandler):
    """A request handler that refuses the requests of foreign web pages before any `do_*` method runs."""

    def _framed_by(self) -> str:
        """The pages that may show an answer in a frame, as the browser reads them in `frame-ancestors`."""
        return "'none'"

    def _is_foreign(self) -> bool:
        host = self.headers.get("Host")
        if host is not None and not _names_this_machine(host):
            return True
        origin = self.headers.get("Origin")
        if origin is not None:
            return host is None or origin.lower() != f"http://{host}".lower()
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

    def end_headers(self) -> None:
        self.send_header(
            "Content-Security-Policy", f"frame-ancestors {self._framed_by()}"
        )
        super().end_headers()
