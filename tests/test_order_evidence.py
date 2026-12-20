"""Verify the isolated Test order without sending requests to a payment provider."""

import io
import json
import sys

import pytest
from test_contract import Client
from test_reconciliation import Notification

from academy.maintenance import Export, Main, Revoke, TestPhase
from academy.payments import Merchant
from academy.store import SQLite

pytestmark = pytest.mark.windows_acceptance


def test_CheckOneTestOrder(tmp_path, monkeypatch, capsys):
    """Distinguish notification, initial key delivery, rotation and terminal revocation."""

    path = tmp_path / "synthetic #1.db"
    client = Client(path, merchant=Merchant("shop", "test-one", "test-two", False))
    client.api.authorize_order = lambda *_: None
    store = client.api.db

    def Check(phase, invoice=None, *, reject=False):
        """Check each point through the CLI without emitting identifying values or changing the database."""

        before = path.read_bytes()
        args = ["maintenance", "--db", str(path), "check-test-order", phase]

        if invoice is not None:
            args.append("--match-invoice")
            monkeypatch.setattr(sys, "stdin", io.StringIO(invoice + "\n"))

        monkeypatch.setattr(sys, "argv", args)

        if reject:
            with pytest.raises(SystemExit, match="^Test (evidence is inconsistent|phase differs from expectation)$"):
                Main()

            assert capsys.readouterr() == ("", "")

        else:
            Main()
            output, errors = capsys.readouterr()
            assert not errors
            assert json.loads(output) == {"phase": phase, "invoice_matched": invoice is not None}

        assert path.read_bytes() == before

    Check("empty")
    Check("empty", "123456789", reject=True)
    assert client.Send("order").status == 200
    invoice = Export(store)["orders"][0]["id"]
    Check("pending", invoice)
    Check("empty", reject=True)
    Check("pending", str(999999999 - int(invoice)), reject=True)
    form = Notification(invoice)
    assert client.Confirm(form).status == 200
    Check("confirmed", invoice)
    Check("recoverable", invoice, reject=True)
    assert client.Send("status").status == 200
    Check("recoverable", invoice)
    assert client.Send("rotate").status == 200
    assert client.Confirm(form).status == 200
    Check("recoverable", invoice)
    store.Run(lambda tx: Revoke(tx, invoice))
    assert client.Confirm(form).status == 200
    Check("revoked", invoice)


def test_InconsistentTestEvidence(tmp_path):
    """Reject orphaned, ambiguous and unrelated evidence, even if aggregate totals look plausible."""

    db = SQLite(tmp_path / "test.db")
    invoice = "123456789"
    digest = "a" * 64
    name = "o:" + invoice
    slot = "stage:ordered"
    index = "r:" + digest
    failed = dict(id=invoice, mode="robokassa-test", amount="10.00", course="zero", status="failed")
    paid = dict(failed, status="paid", hash=digest)

    def Phase(rows):
        """Use a fresh set of synthetic records for each inconsistent state."""

        def Read(tx):
            """Set up synthetic records and inspect the resulting transaction."""

            for key, value in rows.items():
                tx.Put(key, value)

            return TestPhase(tx)

        return db.Run(Read)

    for changes in ({"mode": "local"}, {"course": "other"}, {"amount": "11.00"}, {"id": "987654321"},
                    {"status": "unknown"}, {"hash": digest}):
        with pytest.raises(ValueError):
            Phase({slot: True, name: dict(failed, **changes)})

    for rows in ({slot: True}, {name: failed}, {slot: 1, name: failed}, {index: invoice},
                 {slot: True, name: failed, index: invoice}, {slot: True, name: paid},
                 {slot: True, name: paid, index: "987654321"}, {slot: True, name: paid, index: invoice, "r:b": invoice},
                 {slot: True, name: failed, "o:987654321": dict(failed, id="987654321")}):
        with pytest.raises(ValueError):
            Phase(rows)

    assert Phase({slot: True, name: failed}) == "failed"
