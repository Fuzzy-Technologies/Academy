"""Loopback-only local pilot with silent request handling."""

import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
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

        if path != "/runner.html":
            self.send_header("Content-Security-Policy", CSP)

        for key, value in reply.headers.items():
            self.send_header(key, value)

        self.end_headers()
        self.wfile.write(reply.body)

    do_POST = do_GET


def Create(port=8000, store=None, dist=DIST, merchant=None):
    """Bind the simulator to IPv4 loopback, never a public interface."""

    server = PilotServer(("127.0.0.1", port), Handler)
    server.origin = f"http://127.0.0.1:{server.server_port}"
    server.files = {"/" + f.name: f for f in (dist / "public").iterdir() if f.is_file()}
    server.files["/"] = server.files["/index.html"]
    provider = merchant or Merchant()
    database = LOCAL if provider.local else LOCAL.with_name("merchant-test.db")
    server.app = Academy(store or SQLite(database), Read(dist / "server.json"), provider,
                         lambda key: (dist / "paid" / key).read_bytes(), server.origin)

    return server


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--robokassa-test", action="store_true")
    args = parser.parse_args()

    with Create(args.port, merchant=Merchant.Test() if args.robokassa_test else Merchant()) as app:
        print(app.origin, app.app.merchant.Mode(), flush=True)
        app.serve_forever()
