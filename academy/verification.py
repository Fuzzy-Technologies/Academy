"""Serve synthetic completion status and a separate, private PDF on IPv4 loopback."""

import re
import secrets
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .completion_view import RenderStatus

STATUS_PATH = re.compile(r"/verify/([A-Za-z0-9_-]{43})")
POLICY = ("default-src 'none'; style-src 'unsafe-inline'; img-src data:; "
          "base-uri 'none'; frame-ancestors 'none'; form-action 'none'")


class VerificationServer(ThreadingHTTPServer):
    """Own a short-lived download capability and two read-only callbacks."""

    def __init__(self, port: int, verify: Callable[[str], dict | None], download: Callable[[], bytes]):
        """Bind only the local test host and keep the attachment link out of status pages."""

        self.verify = verify
        self.download = download
        self.download_path = "/download/" + secrets.token_urlsafe(32)
        super().__init__(("127.0.0.1", port), VerificationHandler)
        self.authority = f"127.0.0.1:{self.server_port}"
        self.origin = "http://" + self.authority
        self.download_url = self.origin + self.download_path

    def Silence(self, request, client_address):
        """Suppress default tracebacks on disconnected local clients."""

    handle_error = Silence


class VerificationHandler(BaseHTTPRequestHandler):
    """Allow only exact local status and download requests, without an access log."""

    server: VerificationServer
    timeout = 10

    def log_message(self, *args):
        """Prevent the HTTP server from recording capability URLs."""

    def Reply(self, status: int, data: bytes = b"", *, attachment: bool = False) -> None:
        """Apply the same privacy policy to success, refusal and parser errors."""

        self.close_connection = True
        self.send_response_only(status)
        self.send_header("Content-Type", "application/pdf" if attachment else "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "private, no-store")
        self.send_header("X-Robots-Tag", "noindex, nofollow, noarchive")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", POLICY)
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Connection", "close")

        if status == 405:
            self.send_header("Allow", "GET")

        if attachment:
            self.send_header("Content-Disposition", 'attachment; filename="academy-sample.pdf"')

        self.end_headers()

        if data:
            self.wfile.write(data)

    def Refuse(self, code, message=None, explain=None):
        """Drop parser details and return a uniform refusal for unsupported methods."""

        self.Reply(405 if code == 501 else 400)

    send_error = Refuse

    def do_GET(self):
        """Look up a public projection or fetch the attachment via a different opaque link."""

        if (self.headers.get_all("Host") != [self.server.authority]
                or self.requestline != f"GET {self.path} {self.request_version}"
                or self.request_version not in ("HTTP/1.0", "HTTP/1.1")
                or self.headers.get_all("Content-Length", ["0"]) != ["0"]
                or "Transfer-Encoding" in self.headers):
            self.Reply(400)

            return

        match = STATUS_PATH.fullmatch(self.path)

        try:
            if match:
                record = self.server.verify(match[1])
                data = RenderStatus(record).encode()
                self.Reply(200 if record is not None else 404, data)

            elif self.path.isascii() and secrets.compare_digest(self.path, self.server.download_path):
                self.Reply(200, self.server.download(), attachment=True)

            else:
                self.Reply(404)

        except ValueError:
            self.Reply(404)

        except Exception:
            self.Reply(500)
