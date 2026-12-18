"""Check key-only recovery and bounded cleanup on a synthetic clock."""

import json
import sys
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from test_contract import FILE, Client

from academy import maintenance, recovery
from academy.api import TTL
from academy.cloud import YdbTx
from academy.maintenance import Export, Revoke
from academy.payments import Digest
from academy.recovery import CODE_TTL, CONSENT, COOLDOWN, KEY_GRANTS, MAX_ERRORS, PAGE_SIZE, Cleanup, Recovery
from academy.store import SQLite


@pytest.fixture(name="clock")
def Clock(monkeypatch):
    """Advance the recovery and session clocks together without sleeping."""

    now = [2_000_000_000]
    monkeypatch.setattr(recovery.time, "time", lambda: now[0])

    return now


def test_KeyOnlyAccess(tmp_path, clock):
    """Only proved keys consume a budget. A session expires independently of the sweep."""

    path = tmp_path / "course.db"
    owner, second, unrelated = (Client(path) for _ in range(3))
    key = owner.Buy()
    other_key = unrelated.Buy()
    assert owner.api.recovery is None
    original = owner.headers["cookie"].split("=", 1)[1]
    db = owner.api.db
    invoice = db.Run(lambda tx: tx.Get("r:" + Digest(key)))

    for _ in range(KEY_GRANTS + 1):
        assert second.Send("recover", key="*" * 43).status == 403
        assert second.Send("recover", key="x" * 43).status == 403
        assert second.Send("recover", packet="synthetic progress").status == 403

    assert db.Run(lambda tx: tx.Get("grant:" + invoice)) is None
    assert second.Send(FILE).status == 403

    def Recover(_):
        """Use a separate profile on each concurrent request."""

        return Client(path).Send("recover", key=key)

    with ThreadPoolExecutor(max_workers=4) as pool:
        replies = list(pool.map(Recover, range(KEY_GRANTS + 3)))

    assert sorted(reply.status for reply in replies) == [200] * KEY_GRANTS + [403] * 3
    assert all("Set-Cookie" not in reply.headers for reply in replies if reply.status == 403)
    assert Client(path).Send("recover", key=other_key).status == 200
    assert owner.Send(FILE).status == 200
    clock[0] += COOLDOWN - 1
    assert second.Send("recover", key=key).status == 403
    clock[0] += 1
    assert second.Send("recover", key=key).status == 200
    assert second.Send(FILE).status == 200
    assert second.Send("load").status == 403
    replacement = json.loads(second.Send("rotate").body)["key"]
    assert db.Run(lambda tx: tx.Get("grant:" + invoice))["count"] == 1
    assert Client(path).Send("recover", key=key).status == 403

    clock[0] += TTL - COOLDOWN - 1
    assert owner.Send(FILE).status == 200
    clock[0] += 1
    assert db.Run(lambda tx: tx.Get("s:" + Digest(original))) is not None
    assert owner.Send(FILE).status == owner.Send("rotate").status == 403
    assert second.Send(FILE).status == 200
    assert owner.Send("recover", key=replacement).status == 200

    for value in (original, key, replacement):
        assert value.encode() not in path.read_bytes()
        assert value not in json.dumps(Export(db))


def test_RotationPreservesWindow(tmp_path, clock):
    """Keep the original purchase window across rotation and discard it only at revocation."""

    path = tmp_path / "rotation.db"
    owner = Client(path)
    key = owner.Buy()
    db = owner.api.db
    invoice = db.Run(lambda tx: tx.Get("r:" + Digest(key)))
    sessions = [Client(path) for _ in range(KEY_GRANTS)]

    for session in sessions:
        assert session.Send("recover", key=key).status == 200

    clock[0] += COOLDOWN - 1
    replacement = json.loads(owner.Send("rotate").body)["key"]
    fresh = Client(path)
    assert fresh.Send("recover", key=replacement).status == 403
    assert fresh.Send(FILE).status == 403
    assert sessions[0].Send(FILE).status == 200
    clock[0] += 1
    assert fresh.Send("recover", key=key).status == 403
    assert fresh.Send("recover", key=replacement).status == 200
    assert fresh.Send(FILE).status == 200
    db.Run(lambda tx: Revoke(tx, invoice))
    assert db.Run(lambda tx: tx.Get("grant:" + invoice)) is None

    for session in [owner, fresh, *sessions]:
        assert session.Send(FILE).status == 403

    assert Client(path).Send("recover", key=replacement).status == 403


def test_CodeFailuresCommit(tmp_path, clock, paid_navigation):
    """A rejected verification commits only its attempt, never a new credential."""

    path = tmp_path / "mail.db"
    owner, other = Client(path, paid_navigation), Client(path, paid_navigation)
    sent = []

    for client in (owner, other):
        client.api.recovery = Recovery(b"z" * 32, preview=True)
        client.api.deliver = sent.append

    key = owner.Buy()
    db = owner.api.db
    invoice = db.Run(lambda tx: tx.Get("r:" + Digest(key)))
    bind = dict(purpose="bind", email="student@example.test", consent=CONSENT)
    restore = dict(purpose="restore", email=bind["email"])

    for client, request in ((owner, bind), (other, restore)):
        assert client.Send("mail", **request).status == 200
        code = sent[-1].code
        wrong = ("0" if code[0] != "0" else "1") + code[1:]
        record = request["purpose"] + ":" + invoice

        for _ in range(MAX_ERRORS):
            denied = client.Send("verify", **request, code=wrong)
            assert denied.status == 403 and denied.body == b"{}" and not denied.headers

        assert db.Run(lambda tx: tx.Get(record)) == {"sent": clock[0]}
        assert client.Send("verify", **request, code=code).status == 403
        client.Send("mail", **request)
        assert sent[-1].code == code
        clock[0] += COOLDOWN
        client.Send("mail", **request)
        fresh = sent[-1].code
        assert fresh != code
        assert client.Send("verify", **request, code=fresh).status == 200
        assert db.Run(lambda tx: tx.Get(record)) is None
        assert client.Send("verify", **request, code=fresh).status == 403

    assert other.Send(FILE).status == 200
    clock[0] += COOLDOWN
    other.Send("mail", **restore)
    clock[0] += CODE_TTL
    assert other.Send("verify", **restore, code=sent[-1].code).status == 403
    assert db.Run(lambda tx: tx.Get("restore:" + invoice)) is None

    for revoke in (False, True):
        other.Send("mail", **restore)
        assert db.Run(lambda tx: tx.Get("restore:" + invoice))

        if revoke:
            db.Run(lambda tx: Revoke(tx, invoice))

        else:
            assert owner.Send("rotate").status == 200

        assert db.Run(lambda tx: tx.Get("restore:" + invoice)) is None
        assert other.Send("verify", **restore, code=sent[-1].code).status == 403
        clock[0] += COOLDOWN

    assert other.Send(FILE).status == 403


def test_ExpiryCleanup(tmp_path, clock, monkeypatch):
    """Limit each status sweep and collect idle records without changing durable data."""

    path = tmp_path / "expiry.db"
    client = Client(path)
    db = SQLite(path)
    now = clock[0]
    expired = {f"s:{i:03d}": dict(expires=now) for i in range(PAGE_SIZE + 1)}
    expired.update({"bind:old": {}, "restore:old": dict(sent=now - CODE_TTL), "cool:old": now - COOLDOWN,
                    "grant:old": dict(expires=now)})
    retained = {"s:good": dict(expires=now + 1), "bind:live": dict(sent=now - CODE_TTL + 1),
                "cool:live": now - COOLDOWN + 1, "grant:live": dict(expires=now + 1),
                "restore:unknown": "unknown", "s:unknown": dict(expires="invalid"),
                "progress:old": dict(expires=1), "o:old": dict(expires=1), "r:old": "old"}
    db.Run(lambda tx: [tx.Put(k, v) for k, v in (expired | retained).items()])
    assert client.Send("status").status == 200
    assert db.Run(lambda tx: tx.Get(f"s:{PAGE_SIZE:03d}")) is not None
    assert db.Run(lambda tx: tx.Get("s:000")) is None

    for _ in range(len(recovery.TEMPORARY)):
        assert client.Send("status").status == 200

    assert db.Run(lambda tx: tx.Get("cleanup")) == {"next": now + COOLDOWN}
    assert db.Run(lambda tx: [tx.Get(k) for k in expired]) == [None] * len(expired)
    assert db.Run(lambda tx: {k: tx.Get(k) for k in retained}) == retained
    clock[0] += 1
    assert client.Send("status").status == 200
    assert db.Run(lambda tx: tx.Get("s:good")) is not None
    monkeypatch.setattr(sys, "argv", ["maintenance", "--db", str(path), "cleanup"])
    maintenance.Main()
    assert db.Run(lambda tx: tx.Get("s:good")) is None
    assert db.Run(lambda tx: tx.Get("progress:old")) == retained["progress:old"]

    with pytest.raises(ValueError):
        db.Run(lambda tx: Cleanup(tx, "o:"))


def test_HostedCleanupPage(clock):
    """Exercise exact key bounds and fail closed on missing page completeness."""

    session, tx = Mock(), Mock()
    row = SimpleNamespace(k="s:expired", v=json.dumps(dict(expires=clock[0])))
    result = SimpleNamespace(rows=[row], truncated=False)
    tx.execute.return_value = [result]
    adapter = YdbTx(session, tx)
    assert Cleanup(adapter) == "bind:"
    assert tx.execute.call_args_list[0].args[1] == {"$after": "s:", "$end": "s;", "$limit": PAGE_SIZE}
    assert tx.execute.call_args.args[1] == {"$k": "s:expired"}

    for result.truncated, row.k in ((True, "s:expired"), (False, "progress:old")):
        tx.reset_mock()

        with pytest.raises(ValueError):
            Cleanup(adapter)

        assert tx.execute.call_count == 1
