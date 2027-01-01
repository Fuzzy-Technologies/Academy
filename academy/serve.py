"""Loopback-only local pilot with silent request handling."""

import argparse
from contextlib import suppress
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.util import find_spec
from pathlib import Path
from urllib.parse import urlsplit

from .api import TYPES, Academy, Reply
from .build import DIST, Read
from .payments import Merchant
from .store import LOCAL, SQLite

CSP = ("default-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'self'; "
       "form-action https://auth.robokassa.ru; script-src 'self'; img-src 'self' blob: data:")


class PilotServer(ThreadingHTTPServer):
    """Attach the loopback origin, API and explicit public routes."""

    # Chromium can queue six asset connections while a separate API client
    # checks access. Windows refuses the excess before the handler runs.
    request_queue_size = 32
    origin: str
    app: Academy
    files: dict[str, Path]
    ticket: str
    cookie_name: str
    start_url: str
    sample: bool


class Handler(BaseHTTPRequestHandler):
    """Do not write HTTP lines, cookies, forms or exceptions to access logs."""

    server: PilotServer
    csp = CSP
    protocol_version = "HTTP/1.1"
    timeout = 10

    def HandleConnection(self):
        """A browser can close an idle asset connection between two requests."""

        with suppress(ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
            super().handle()

    handle = HandleConnection

    def log_message(self, *args):
        """Suppress the standard library access log."""

    def do_GET(self):
        """Serve the web allowlist or dispatch the API."""

        if not self.Admit():
            return

        path = urlsplit(self.path).path

        try:
            if path.startswith("/api/"):
                headers = {k.lower(): v for k, v in self.headers.items()}
                length = max(0, min(16385, int(headers.get("content-length", 0))))
                reply = self.server.app.Handle(self.command, path, headers, self.rfile.read(length))

            elif (self.command == "GET" and path.startswith("/verify/") and self.server.app.certificates
                  and self.headers.get_all("Host") == [self.server.origin.removeprefix("http://")]):
                reply = self.server.app.certificates.Status(self.path)

            elif path in ("/success", "/fail"):
                reply = Reply(b"", status=303, headers={"Location": "/#" + path[1:]})

            elif self.command == "GET" and path in self.server.files:
                file = self.server.files[path]
                reply = Reply(file.read_bytes(), TYPES[file.suffix[1:]])

            else:
                reply = Reply(b"{}", status=404)

        except Exception:
            reply = Reply(b"{}", status=500)

        self.send_response(reply.status)
        # Reuse connections only for bodyless static GETs. In particular, never
        # interpret a leftover byte from a bounded API read as a new request.
        if (self.command != "GET" or path not in self.server.files or reply.status != 200
                or "Content-Length" in self.headers or "Transfer-Encoding" in self.headers):
            self.send_header("Connection", "close")

        self.send_header("Content-Type", reply.mime + ("; charset=utf-8" if reply.mime.startswith("text/") else ""))
        self.send_header("Content-Length", str(len(reply.body)))
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "public, max-age=86400" if path.startswith("/py-") else "no-store")

        if path == "/catalog.json" and self.server.app.certificates:
            self.send_header("X-Academy-Demo-Certificate", "zero")

        if path != "/runner.html" and "Content-Security-Policy" not in reply.headers:
            self.send_header("Content-Security-Policy", self.csp)

        for key, value in reply.headers.items():
            self.send_header(key, value)

        # A browser can leave during either write. The operation has already finished.
        with suppress(ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
            self.end_headers()
            self.wfile.write(reply.body)

    do_POST = do_GET

    def Admit(self):
        """The normal loopback pilot needs no additional author invitation."""

        return True


def Create(port=8000, store=None, dist=DIST, merchant=None, *, handler=Handler, server_type=PilotServer):
    """Bind the simulator to IPv4 loopback, never a public interface."""

    server = server_type(("127.0.0.1", port), handler)
    server.origin = f"http://127.0.0.1:{server.server_port}"
    public = dist / "public"
    server.files = {"/" + f.relative_to(public).as_posix(): f for f in public.rglob("*") if f.is_file()}
    server.files["/"] = server.files["/index.html"]
    provider = merchant or Merchant()
    database = LOCAL if provider.local else LOCAL.with_name("merchant-test.db")
    server.app = Academy(store or SQLite(database), Read(dist / "server.json"), provider,
                         lambda key: (dist / "paid" / key).read_bytes(), server.origin)

    if provider.local and handler is Handler:
        if (dist / "paid/zero").is_dir() and find_spec("playwright") is not None:
            from .certificates import Certificates, PrinterReady, Supported

            if Supported(server.app.courses.get("zero", {})) and PrinterReady():
                server.app.certificates = Certificates(server.app)

    return server


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--robokassa-test", action="store_true")
    args = parser.parse_args()

    with Create(args.port, merchant=Merchant.Test() if args.robokassa_test else Merchant()) as app:
        print(app.origin, app.app.merchant.Mode(), flush=True)
        app.serve_forever()
