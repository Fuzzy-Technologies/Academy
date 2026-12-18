"""Loopback-only local pilot with silent request handling."""

import argparse
import os
import secrets
from contextlib import suppress
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.util import find_spec
from pathlib import Path
from urllib.parse import urlsplit

from .api import TYPES, Academy, Reply
from .build import DIST, Read
from .payments import Merchant
from .recovery import Recovery
from .store import LOCAL, SQLite

CSP = ("default-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'self'; "
       "form-action https://auth.robokassa.ru; script-src 'self'; img-src 'self' blob: data:")


class PilotServer(ThreadingHTTPServer):
    """Attach the loopback origin, API and explicit public routes."""

    origin: str
    app: Academy
    files: dict[str, Path]


class Handler(BaseHTTPRequestHandler):
    """Do not write HTTP lines, cookies, forms or exceptions to access logs."""

    server: PilotServer

    def log_message(self, *args):
        """Suppress the standard library access log."""

    def do_GET(self):
        """Serve the web allowlist or dispatch the API."""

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
        self.send_header("Content-Type", reply.mime + ("; charset=utf-8" if reply.mime.startswith("text/") else ""))
        self.send_header("Content-Length", str(len(reply.body)))
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "public, max-age=86400" if path.startswith("/py-") else "no-store")

        if path == "/catalog.json" and self.server.app.certificates:
            self.send_header("X-Academy-Demo-Certificate", "zero")

        if path != "/runner.html" and "Content-Security-Policy" not in reply.headers:
            self.send_header("Content-Security-Policy", CSP)

        for key, value in reply.headers.items():
            self.send_header(key, value)

        # A browser can leave during either write. The operation has already finished.
        with suppress(ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
            self.end_headers()
            self.wfile.write(reply.body)

    do_POST = do_GET


def Preview(app, folder):
    """Emulate an inbox for synthetic addresses on the loopback server only."""

    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    secret = folder / "preview.key"

    if not secret.exists():
        with os.fdopen(os.open(secret, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb") as file:
            file.write(secrets.token_bytes(32))

    def Save(message):
        """Only the developer's local filesystem receives the test code."""

        with os.fdopen(os.open(folder / "latest-code.txt", os.O_CREAT | os.O_TRUNC | os.O_WRONLY, 0o600), "w") as file:
            file.write(message.code)

    app.recovery = Recovery(secret.read_bytes(), preview=True)
    app.deliver = Save


def Create(port=8000, store=None, dist=DIST, merchant=None):
    """Bind the simulator to IPv4 loopback, never a public interface."""

    server = PilotServer(("127.0.0.1", port), Handler)
    server.origin = f"http://127.0.0.1:{server.server_port}"
    public = dist / "public"
    server.files = {"/" + f.relative_to(public).as_posix(): f for f in public.rglob("*") if f.is_file()}
    server.files["/"] = server.files["/index.html"]
    provider = merchant or Merchant()
    database = LOCAL if provider.local else LOCAL.with_name("merchant-test.db")
    server.app = Academy(store or SQLite(database), Read(dist / "server.json"), provider,
                         lambda key: (dist / "paid" / key).read_bytes(), server.origin)

    if provider.local:
        if any(course["access"] == "paid" for course in server.app.courses.values()):
            Preview(server.app, server.app.db.path.parent)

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
