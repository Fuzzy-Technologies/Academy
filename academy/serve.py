"""Loopback-only local pilot with silent request handling."""

import argparse
import os
import secrets
from contextlib import suppress
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from .api import TYPES, Academy, Reply
from .build import DIST, Read
from .payments import Merchant
from .practice_help import PracticeReports
from .recovery import Recovery
from .store import LOCAL, SQLite

CSP = ("default-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'self'; "
       "form-action https://auth.robokassa.ru; script-src 'self'; img-src 'self' blob: data:")


class PilotServer(ThreadingHTTPServer):
    """Attach the loopback origin, API and explicit public routes."""

    origin: str
    app: Academy
    files: dict[str, Path]
    reports: PracticeReports | None = None


class Handler(BaseHTTPRequestHandler):
    """Do not write HTTP lines, cookies, forms or exceptions to access logs."""

    server: PilotServer

    def log_message(self, *args):
        """Suppress the standard library access log."""

    def do_GET(self):
        """Serve the web allowlist or dispatch the API."""

        path = urlsplit(self.path).path

        try:
            if path == "/api/practice-feedback" and self.server.reports is not None:
                size = self.headers.get("Content-Length", "")

                if (self.command != "POST" or self.path != path or self.headers.get("Origin") != self.server.origin
                        or self.headers.get("Content-Type") != "application/json" or not size.isdecimal()
                        or len(size) > 3 or not 1 <= int(size) <= 512):
                    reply = Reply(b"{}", status=400)

                else:
                    reply = self.server.reports.Accept(self.rfile.read(int(size)))

            elif path.startswith("/api/"):
                headers = {k.lower(): v for k, v in self.headers.items()}
                length = max(0, min(16385, int(headers.get("content-length", 0))))
                reply = self.server.app.Handle(self.command, path, headers, self.rfile.read(length))

            elif path in ("/success", "/fail"):
                reply = Reply(b"", status=303, headers={"Location": "/#" + path[1:]})

            elif self.command == "GET" and path in self.server.files:
                file = self.server.files[path]
                reply = Reply(file.read_bytes(), TYPES[file.suffix[1:]])

                if self.server.reports is not None and path in ("/", "/index.html"):
                    reply.body = reply.body.replace(b"<html ", b"<html data-practice-reports ", 1)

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

        if path != "/runner.html":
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


def Create(port=8000, store=None, dist=DIST, merchant=None, practice_reports=False):
    """Bind the simulator to IPv4 loopback, never a public interface."""

    if practice_reports and merchant is not None and not merchant.local:
        raise ValueError("Practice reports require the local simulator")

    config = Read(dist / "server.json")
    reports = PracticeReports({c["id"]: c for c in config["courses"]}) if practice_reports else None
    server = PilotServer(("127.0.0.1", port), Handler)
    server.reports = reports
    server.origin = f"http://127.0.0.1:{server.server_port}"
    public = dist / "public"
    server.files = {"/" + f.relative_to(public).as_posix(): f for f in public.rglob("*") if f.is_file()}
    server.files["/"] = server.files["/index.html"]
    provider = merchant or Merchant()
    database = LOCAL if provider.local else LOCAL.with_name("merchant-test.db")
    server.app = Academy(store or SQLite(database), config, provider,
                         lambda key: (dist / "paid" / key).read_bytes(), server.origin)

    if provider.local:
        Preview(server.app, server.app.db.path.parent)

    return server


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--robokassa-test", action="store_true")
    parser.add_argument("--practice-reports", action="store_true")
    args = parser.parse_args()

    with Create(args.port, merchant=Merchant.Test() if args.robokassa_test else Merchant(),
                practice_reports=args.practice_reports) as app:
        print(app.origin, app.app.merchant.Mode(), flush=True)
        app.serve_forever()
