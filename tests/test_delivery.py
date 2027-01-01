"""Verify every public and restricted Course 0 route on an isolated loopback server."""

import hashlib
import socket
import threading
import unittest
from contextlib import closing, contextmanager
from email.message import Message
from http.client import HTTPConnection, HTTPSConnection
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from academy.build import DIST
from academy.delivery import (
    RESTRICTED,
    CheckCookies,
    CheckFile,
    Inventory,
    Mismatch,
    PreviewConnection,
    Restricted,
    Stage,
    Verify,
)
from academy.maintenance import Export, Revoke
from academy.serve import Create, Handler
from academy.store import SQLite

HOST = "demo.apigw.yandexcloud.net"
ORIGIN = "https://" + HOST
PASS = hashlib.sha256(b"synthetic preview").hexdigest()
EDGE = f"_yasc=synthetic; Domain=.{HOST}; Path=/; Expires=Wed, 01 Jan 2031 00:00:00 GMT; SameSite=None; Secure"


@contextmanager
def Pilot():
    """Never use a hosted store, payment system or a persistent local session."""

    with TemporaryDirectory() as work, Create(port=0, store=SQLite(Path(work) / "pilot.db")) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()

        try:
            with closing(HTTPConnection(*server.server_address, timeout=10)) as client:
                yield server, client

        finally:
            server.shutdown()
            thread.join()


class DeliveryTests(unittest.TestCase):
    """Check release identity, anonymous reads, a single local grant and terminal revocation."""

    def test_DisabledStage(self):
        """Require the actual disabled status and the complete server build before a remote rehearsal."""

        with Pilot() as (server, client):
            with self.assertRaises(Mismatch):
                Verify(client, server.origin, DIST)

            server.app.merchant = None
            expected = 1 + sum(p.is_file() for p in (DIST / "public").rglob("*"))
            self.assertEqual(Verify(client, server.origin, DIST), (expected, 13))
            self.assertEqual(Export(server.app.db)["orders"], [])

    def test_GrantAndRevocation(self):
        """Compare every response before and after a simulated checkout, then revoke the same order."""

        with Pilot() as (server, client):
            headers = {"Origin": server.origin, "Content-Type": "application/json"}
            self.assertEqual(Restricted(client, DIST), 13)
            client.request("POST", "/api/zero/order", b"{}", headers)

            with client.getresponse() as reply:
                self.assertEqual(reply.status, 200)
                cookie = reply.getheader("Set-Cookie").split(";")[0]
                reply.read()

            self.assertEqual(Restricted(client, DIST, cookie=cookie), 13)
            client.request("POST", "/api/zero/simulate", b'{"success":true}', dict(headers, Cookie=cookie))

            with client.getresponse() as reply:
                self.assertEqual(reply.status, 200)
                reply.read()

            self.assertEqual(Restricted(client, DIST, cookie=cookie, granted=True), 13)

            with closing(HTTPConnection(*server.server_address, timeout=10)) as guest:
                self.assertEqual(Restricted(guest, DIST), 13)

            order, = Export(server.app.db)["orders"]
            self.assertEqual(order["status"], "paid")
            server.app.db.Run(lambda tx: Revoke(tx, order["id"]))
            self.assertEqual(Restricted(client, DIST, cookie=cookie), 13)

    def test_WrongDelivery(self):
        """Reject redirects, missing files, changed bytes, false denials and a truncated inventory."""

        with Pilot() as (server, client):
            index = server.files["/"]

            for route in ("/success", "/missing", "/privacy-en.html"):
                with self.assertRaises(Mismatch):
                    CheckFile(client, route, index)

            with self.assertRaises(Mismatch):
                CheckFile(client, "/", index, private=True, denied=True)

            self.assertIsNone(client.sock)
            CheckFile(client, "/", index)

            with self.assertRaises(Mismatch):
                CheckFile(client, "/api/zero/files/beacon-en.ipynb", index, private=True)

            with patch.object(Path, "iterdir", return_value=iter([])):
                with self.assertRaises(Mismatch):
                    Inventory(DIST)

            self.assertEqual(len(RESTRICTED), 13)

    def test_OfflineByDefault(self):
        """Reject non-test origins before opening a connection, including paths and credentials."""

        with patch.object(HTTPSConnection, "connect") as connect:
            for invalid in ("", "http://" + HOST, "https://example.org", ORIGIN + "/", ORIGIN + ":443",
                            ORIGIN + ".example.org", ORIGIN + "?lang=ru", ORIGIN.replace("demo", "user@demo"),
                            ORIGIN.replace("demo", "different")):
                with self.assertRaises(Mismatch):
                    Stage(invalid, gateway_host=HOST, preview_pass=PASS)

            for host, token in (("", PASS), (ORIGIN, PASS), (HOST, ""), (HOST, PASS.upper()), (HOST, PASS + "\n")):
                with self.assertRaises(Mismatch):
                    Stage(ORIGIN, gateway_host=host, preview_pass=token)

            with self.assertRaises(Mismatch):
                Stage(ORIGIN)

            with closing(PreviewConnection(ORIGIN, HOST, PASS)) as connection:
                for url in ("//other.example", "https://other.example/"):
                    with self.assertRaises(Mismatch):
                        CheckFile(connection, url, DIST / "public/index.html")

                with self.assertRaises(Mismatch):
                    connection.Headers("POST", "/api/zero/order")

                with self.assertRaises(Mismatch):
                    Restricted(connection, DIST, cookie="synthetic")

                connection.host = "other.apigw.yandexcloud.net"

                with self.assertRaises(Mismatch):
                    connection.Headers("GET", "/")

            connect.assert_not_called()

    def test_AnonymousCookies(self):
        """Reject extra state even alongside the expected gateway header."""

        with closing(PreviewConnection(ORIGIN, HOST, PASS)) as connection:
            CheckCookies(connection, Message())

            for value in (EDGE, EDGE.replace("." + HOST, HOST)):
                headers = Message()
                headers["Set-Cookie"] = value
                CheckCookies(connection, headers)

                with self.assertRaises(Mismatch):
                    CheckCookies(HTTPConnection("localhost"), headers)

            for values in ([""], ["session=synthetic"], [EDGE, EDGE], [EDGE, "session=synthetic"],
                           [EDGE + ", session=synthetic"], [EDGE.replace(HOST, "apigw.yandexcloud.net")],
                           [EDGE.replace("_yasc", "session")], [EDGE.removesuffix("; Secure")],
                           [EDGE.replace("Path=/", "Path=/api")], [EDGE + "; Path=/"]):
                headers = Message()

                for value in values:
                    headers["Set-Cookie"] = value

                with self.assertRaises(Mismatch):
                    CheckCookies(connection, headers)

            headers = Message()
            headers["Set-Cookie2"] = EDGE

            with self.assertRaises(Mismatch):
                CheckCookies(connection, headers)

    def test_PinnedPreview(self):
        """Check all headers in memory against a loopback fixture and stop at the first redirect."""

        with Pilot() as (server, _):
            server.app.origin = ORIGIN
            server.app.merchant = None
            seen = []
            extra = set()
            finish = Handler.end_headers

            def Connect(connection):
                """Replace only the transport, keeping the production request logic."""

                connection.sock = socket.create_connection(server.server_address, timeout=10)

            def Observe(handler):
                """Record only whether this request had the expected single synthetic header."""

                seen.append(handler.headers.get_all("X-Academy-Preview") == [PASS] and
                            handler.headers.get("Host") == HOST and not handler.headers.get("Cookie"))
                handler.send_header("Set-Cookie", EDGE)

                if handler.path in extra:
                    handler.send_header("Set-Cookie", "session=synthetic")

                finish(handler)

            with patch.object(HTTPSConnection, "connect", Connect), patch.object(Handler, "end_headers", Observe):
                public, restricted = Stage(ORIGIN, gateway_host=HOST, preview_pass=PASS)
                self.assertEqual(seen, [True] * (1 + public + restricted))
                extra.add("/")

                with self.assertRaises(Mismatch):
                    Stage(ORIGIN, gateway_host=HOST, preview_pass=PASS)

                extra.clear()
                seen.clear()

                with patch("academy.delivery.Inventory", return_value={"/success": server.files["/"]}):
                    with self.assertRaises(Mismatch):
                        Stage(ORIGIN, gateway_host=HOST, preview_pass=PASS)

                self.assertEqual(seen, [True, True])
