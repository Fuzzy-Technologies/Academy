"""Verify every public and restricted Course 0 route on an isolated loopback server."""

import threading
import unittest
from contextlib import closing, contextmanager
from http.client import HTTPConnection
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from academy.build import DIST
from academy.delivery import RESTRICTED, CheckFile, Inventory, Mismatch, Restricted, Stage, Verify
from academy.maintenance import Export, Revoke
from academy.serve import Create
from academy.store import SQLite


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

            with self.assertRaises(Mismatch):
                CheckFile(client, "/api/zero/files/beacon-en.ipynb", index, private=True)

            with patch.object(Path, "iterdir", return_value=iter([])):
                with self.assertRaises(Mismatch):
                    Inventory(DIST)

            self.assertEqual(len(RESTRICTED), 13)

    def test_OfflineByDefault(self):
        """Reject non-test origins before opening a connection, including paths and credentials."""

        with patch("academy.delivery.HTTPSConnection") as connect:
            origin = "https://demo.apigw.yandexcloud.net"

            for invalid in ("", "http://demo.apigw.yandexcloud.net", "https://example.org", origin + "/",
                            origin + ".example.org", origin + "?lang=ru", origin.replace("demo", "user@demo")):
                with self.assertRaises(Mismatch):
                    Stage(invalid)

            connect.assert_not_called()

            with patch("academy.delivery.Verify", return_value=(69, 13)) as check:
                self.assertEqual(Stage(origin), (69, 13))
                connect.assert_called_once_with("demo.apigw.yandexcloud.net", timeout=15)
                check.assert_called_once_with(connect.return_value, origin, DIST)
