"""Rehearse isolated recovery with in-memory synthetic envelopes and local pilot records."""

import base64
import json
import sqlite3
import sys
import time
from contextlib import closing
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pyrage
import pytest
from pilot_fixture import SyntheticRelease, SyntheticZip
from test_contract import FILE, Client

from academy.api import Progress
from academy.backup import SCHEMA, Digest, Encode, Guide, Snapshot, Versions
from academy.cloud import AuthorizeOrder
from academy.maintenance import Export, Revoke
from academy.payments import Merchant
from academy.restore import MAX_AGE, Main, Populate, Records, Restore

REVISION = "8" * 40


def Envelope(case):
    """Use a transient test identity to exercise actual decryption and manifest checks."""

    snapshot = case.snapshot
    files = dict(case.files)
    files.update({"data.json": Encode(snapshot), "schema.json": Encode(case.schema), "RECOVERY.md": Guide(REVISION)})
    manifest = dict(format=1, revision=REVISION, orders=len(snapshot["orders"]), sha256=Versions(files),
                    selected={key: row["revision"] for key, row in snapshot["progress"].items()})
    files["manifest.json"] = Encode(manifest)
    case.data = pyrage.encrypt(SyntheticZip(files), [case.identity.to_public()])
    case.digest = Digest(case.data)
    case.ledger["archive"] = case.digest


@pytest.fixture(name="case")
def Case(tmp_path):
    """Save two synthetic purchases before rotating one key and revoking the other."""

    files = SyntheticRelease()
    (tmp_path / "server.json").write_bytes(files["objects/server.json"])
    db = tmp_path / "synthetic.db"
    first, second = Client(db, tmp_path), Client(db, tmp_path)
    previous, revoked = first.Buy(), second.Buy()

    for index, owner in enumerate((first, second)):
        packet = base64.b64encode(b"\x01" + bytes([index]) * 60).decode()
        # Simulate records created before demo progress moved entirely to the browser.
        digest = Digest((previous, revoked)[index].encode())
        invoice = owner.api.db.Run(lambda tx: tx.Get("r:" + digest))
        data = dict(revision=0, packet=packet)
        assert owner.api.db.Run(lambda tx: Progress(tx, invoice, "save", data)).status == 200

    store = first.api.db
    selected = {row["id"]: 1 for row in Export(store)["orders"]}
    snapshot = store.Run(lambda tx: Snapshot(tx, selected))
    active, = [row for row in snapshot["orders"] if row["hash"] == Digest(previous.encode())]
    removed, = [row for row in snapshot["orders"] if row != active]
    latest = json.loads(first.Send("rotate").body)["key"]
    store.Run(lambda tx: Revoke(tx, removed["id"]))
    invoice = active["id"]
    ledger = dict(schema=1, operation=8, as_of=int(time.time()), orders=Export(store)["orders"],
                  rotations={invoice: dict(before=active["hash"], after=Digest(latest.encode()))},
                  progress={invoice: Digest(Encode(snapshot["progress"][invoice]))})
    target = tmp_path / "empty"
    target.mkdir()
    case = SimpleNamespace(ledger=ledger, snapshot=snapshot, files=files, schema=SCHEMA, target=target,
                           identity=pyrage.x25519.Identity.generate(), invoice=invoice, revoked=revoked,
                           previous=previous, current=latest, first=first, second=second)
    Envelope(case)

    return case


def Rebuild(case):
    """Pin the independently checked operation for each synthetic recovery."""

    current = Encode(case.ledger)

    return Restore(case.data, case.digest, REVISION, str(case.identity), current, Digest(current), 8, case.target)


def test_RestorePilot(case):
    """Verify every file, current grant, refunded denial and absence of old sessions."""

    result = Rebuild(case)
    assert result["orders"] == 2 and result["last_operation"] == 8 and result["seconds"] >= 0
    print("Synthetic recovery seconds", result["seconds"], "last operation", result["last_operation"])
    pilot = case.target / "pilot"

    for name, content in case.files.items():
        assert (pilot / name).read_bytes() == content

    assert not (pilot / "data.json").exists()
    db, dist = pilot / "pilot.db", pilot / "objects"

    with closing(sqlite3.connect(db)) as check:
        rows = Records(check)

    assert set(rows) == {"o:" + row["id"] for row in case.ledger["orders"]} | {
        "progress:" + case.invoice, "r:" + Digest(case.current.encode())
    }
    disabled = Client(db, dist)
    disabled.api.merchant = None
    assert json.loads(disabled.Send("status").body) == {"status": "disabled"}
    assert disabled.Send("order").status == 403

    for prior in (case.first, case.second):
        user = Client(db, dist)
        user.headers.update(prior.headers)
        assert user.Send(FILE).status == 403

    fresh = Client(db, dist)

    for key in (case.previous, case.revoked):
        assert fresh.Send("recover", key=key).status == 403

    assert fresh.Send("recover", key=case.current).status == 200
    assert fresh.Send(FILE).body == case.files["objects/paid/zero/beacon-en.ipynb"]
    assert rows["progress:" + case.invoice] == case.snapshot["progress"][case.invoice]
    assert fresh.Send("load").status == 403


@pytest.mark.parametrize("reason", [
    "damaged", "schema", "snapshot", "stale", "future", "operation", "incomplete", "conflict", "key",
    "packet", "foreign", "occupied", "instructor", "collision", "traversal", "resurrection", "hash", "amount",
])
def test_RestoreRefusal(case, reason):
    """Reject invalid inputs before any staging directory or target row can be created."""

    current = case.ledger
    active, = [row for row in current["orders"] if row["status"] == "paid"]
    revoked, = [row for row in case.snapshot["orders"] if row["id"] != case.invoice]

    if reason == "damaged":
        case.data = case.data[:-1]

    elif reason == "schema":
        case.schema = dict(SCHEMA, schema=2)

    elif reason == "snapshot":
        case.snapshot["schema"] = 2

    elif reason == "stale":
        current["as_of"] -= MAX_AGE + 1

    elif reason == "future":
        current["as_of"] += MAX_AGE

    elif reason == "operation":
        current["operation"] -= 1

    elif reason == "incomplete":
        current["orders"].pop()

    elif reason == "conflict":
        active["status"] = "pending"
        active.pop("hash")

    elif reason == "key":
        current["rotations"] = {}

    elif reason == "packet":
        case.snapshot["progress"][case.invoice]["packet"] = "AAAA"

    elif reason == "foreign":
        case.snapshot["progress"][case.invoice] = case.snapshot["progress"][revoked["id"]]

    elif reason == "occupied":
        (case.target / "owner.txt").write_bytes(b"untouched")

    elif reason == "instructor":
        case.files.pop("source/courses/zero/beacon.ipynb")

    elif reason == "collision":
        case.files["source/ACADEMY/API.PY"] = b"duplicate"

    elif reason == "traversal":
        case.files["source/../outside"] = b"invalid"

    elif reason == "resurrection":
        old, = [row for row in case.snapshot["orders"] if row["id"] == case.invoice]
        old.update(status="revoked")
        old.pop("hash")
        case.snapshot["progress"].pop(case.invoice)

    elif reason == "hash":
        active["hash"] = revoked["hash"]

    else:
        active["amount"] = "9.00"

    if reason != "damaged":
        Envelope(case)

    before = {path: path.read_bytes() for path in case.target.iterdir()}

    with pytest.raises(ValueError):
        Rebuild(case)

    assert before == {path: path.read_bytes() for path in case.target.iterdir()}


def test_RestoreTarget(case):
    """Reject unrelated rows and conflicting schema, and roll back a partial insertion."""

    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("CREATE TABLE records (k TEXT PRIMARY KEY, v BLOB)")

        with pytest.raises(ValueError, match="schema"):
            Populate(db, case.snapshot, case.ledger, 8)

    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("CREATE TABLE records (k TEXT PRIMARY KEY, v TEXT NOT NULL)")
        db.execute("INSERT INTO records VALUES ('s:old','{}')")
        db.commit()

        with pytest.raises(ValueError, match="Occupied"):
            Populate(db, case.snapshot, case.ledger, 8)

        assert Records(db) == {"s:old": {}}
        db.execute("DELETE FROM records")
        db.execute("CREATE TRIGGER reject_progress BEFORE INSERT ON records WHEN NEW.k LIKE 'progress:%' "
                   "BEGIN SELECT RAISE(FAIL, 'test'); END")
        db.commit()

        with pytest.raises(sqlite3.IntegrityError):
            Populate(db, case.snapshot, case.ledger, 8)

        assert Records(db) == {}


def test_RestoreCheckpoint(case):
    """Block a swapped ledger, repeated JSON key or a rollback to another archived release."""

    ledger = Encode(case.ledger)
    duplicate = b'{"operation":7,' + ledger[1:]
    wrong = Encode(dict(case.ledger, archive="1" * 64))

    for data, digest in ((ledger, "0" * 64), (duplicate, Digest(duplicate)), (wrong, Digest(wrong))):
        with pytest.raises(ValueError):
            Restore(case.data, case.digest, REVISION, str(case.identity), data, digest, 8, case.target)

        assert not list(case.target.iterdir())


def test_RestoreBinding(case):
    """Keep only the confirmed email index and never import a pending challenge."""

    active, = [row for row in case.ledger["orders"] if row["status"] == "paid"]
    tag = Digest(b"synthetic binding")
    active.update(email_tag=tag, email_consent=dict(version="2026-12-14", confirmed=int(time.time())))
    Rebuild(case)

    with closing(sqlite3.connect(case.target / "pilot/pilot.db")) as db:
        rows = Records(db)
        assert rows["e:" + tag] == active["id"]
        assert not any(key.startswith(("s:", "bind:", "restore:")) for key in rows)


def test_RestoreWriteFailure(case, monkeypatch):
    """Discard staging if the read-back differs, preserving the isolated destination."""

    from pathlib import Path

    read = Path.read_bytes
    monkeypatch.setattr(Path, "read_bytes", lambda path: b"incomplete" if path.name == "pilot.db" else read(path))

    with pytest.raises(ValueError, match="Incomplete restored file"):
        Rebuild(case)

    assert not list(case.target.iterdir())


def ProviderHistory(case, before, current):
    """Keep one synthetic test invoice and retain recovery state only for paid records."""

    for history, status in ((case.snapshot, before), (case.ledger, current)):
        order, = [row for row in history["orders"] if row["id"] == case.invoice]
        order.update(mode="robokassa-test", status=status)
        history["orders"] = [order]
        history["progress"] = {case.invoice: history["progress"][case.invoice]} if status == "paid" else {}

        if status != "paid":
            order.pop("hash")

    if current != "paid":
        case.ledger["rotations"] = {}

    Envelope(case)


@pytest.mark.parametrize(("before", "current"), [
    ("pending", "paid"), ("pending", "failed"),
    ("paid", "pending"), ("paid", "failed"),
    ("failed", "pending"), ("failed", "paid"),
    ("revoked", "pending"), ("revoked", "paid"), ("revoked", "failed"),
])
def test_RestoreProviderConflict(case, before, current):
    """Require independent reconciliation before importing any non-revocation status change."""

    ProviderHistory(case, before, current)

    with pytest.raises(ValueError, match="Conflicting payment history"):
        Rebuild(case)

    assert not list(case.target.iterdir())


@pytest.mark.parametrize(("before", "current"), [
    ("pending", "pending"), ("paid", "paid"), ("failed", "failed"), ("revoked", "revoked"),
    ("pending", "revoked"), ("paid", "revoked"), ("failed", "revoked"),
])
def test_RestoreCommand(case, tmp_path, monkeypatch, capsys, before, current):
    """Keep the one-order allowance consumed even after failure, refund or duplicate notification."""

    ProviderHistory(case, before, current)
    copy = tmp_path / "synthetic.age"
    copy.write_bytes(case.data)
    key = tmp_path / "synthetic.key"
    key.write_text(str(case.identity), encoding="utf-8")
    ledger = tmp_path / "current.json"
    ledger.write_bytes(Encode(case.ledger))
    monkeypatch.setattr(sys, "argv", ["restore", str(copy), str(case.target), "--identity", str(key),
                                     "--revision", REVISION, "--sha256", case.digest, "--ledger", str(ledger),
                                     "--ledger-sha256", Digest(ledger.read_bytes()), "--last-operation", "8"])
    Main()
    result = json.loads(capsys.readouterr().out)
    assert set(result) == {"last_operation", "orders", "seconds"} and result["orders"] == 1

    pilot = case.target / "pilot"
    path = pilot / "pilot.db"

    with closing(sqlite3.connect(path)) as db:
        rows = Records(db)
        assert rows["stage:ordered"] is True
        assert rows["o:" + case.invoice] == case.ledger["orders"][0]
        assert "grant:" + case.invoice not in rows

    token = "b" * 64
    start = datetime.now(UTC) - timedelta(minutes=1)
    monkeypatch.setenv("ACADEMY_ORDER_START", start.strftime("%Y-%m-%dT%H:%M:%SZ"))
    monkeypatch.setenv("ACADEMY_ORDER_DIGEST", Digest(token.encode()))
    client = Client(path, pilot / "objects", Merchant("shop", "test-one", "test-two", False))
    client.api.authorize_order = AuthorizeOrder
    client.headers["x-academy-test"] = token
    AuthorizeOrder("zero", client.api.courses["zero"], client.headers)
    assert client.Send("order").status == 403

    if current in ("paid", "revoked"):
        signature = Digest(f"10.00:{case.invoice}:test-two".encode())
        form = dict(InvId=case.invoice, OutSum="10.00", SignatureValue=signature)

        for _ in range(2):
            assert client.Confirm(form).body == ("OK" + case.invoice).encode()

    with closing(sqlite3.connect(path)) as db:
        assert Records(db) == rows

    assert client.Send("recover", key=case.previous).status == 403
    expected = 200 if current == "paid" else 403
    assert client.Send("recover", key=case.current).status == expected
    assert client.Send(FILE).status == expected
