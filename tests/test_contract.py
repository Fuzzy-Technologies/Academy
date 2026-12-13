"""Payment, delivery, publication, backup and authoring boundaries."""

import hashlib
import json
import shutil
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlencode

import nbformat
import pytest

from academy.api import Academy
from academy.build import Build, DIST, ROOT, Read, Write
from academy.maintenance import Export, Restore, Revoke
from academy.payments import Merchant, Refused
from academy.store import SQLite

ORIGIN = "https://academy.example"
FILE = "files/beacon-en.ipynb"


class Client:
    """Use a separate cookie jar per simulated browser."""

    def __init__(self, path, dist=DIST, merchant=None):
        """Keep the test transport independent of the web server."""

        self.api = Academy(SQLite(path), Read(dist / "server.json"), merchant or Merchant(),
                           lambda key: (dist / "paid" / key).read_bytes(), ORIGIN)
        self.headers = {"origin": ORIGIN, "content-type": "application/json"}

    def Send(self, action, slug="zero", **data):
        """Pass through the same HTTP contracts including minted sessions."""

        method = "GET" if action.startswith("files/") else "POST"
        response = self.api.Handle(method, f"/api/{slug}/{action}", self.headers, json.dumps(data).encode())

        if "Set-Cookie" in response.headers:
            cookie = response.headers["Set-Cookie"]
            assert "HttpOnly" in cookie and "SameSite=Lax" in cookie and "Secure" in cookie
            self.headers["cookie"] = cookie.split(";")[0]

        return response

    def Confirm(self, form):
        """Use the external form callback, with no browser session."""

        return self.api.Handle("POST", "/api/result", {}, urlencode(form).encode())

    def Buy(self):
        """Pay locally and claim the recovery value exactly once."""

        assert self.Send("order").status == 200
        assert self.Send("simulate", success=True).status == 200
        key = json.loads(self.Send("status").body)["key"]
        assert "key" not in json.loads(self.Send("status").body)

        return key


def test_TestMerchantAndNotifications(tmp_path):
    """Simulated merchant vectors are not evidence of live provider acceptance."""

    merchant = Merchant("shop", "test-one", "test-two", False)
    client = Client(tmp_path / "test.db", merchant=merchant)
    assert client.Send(FILE).status == 403
    assert client.Send("files/watch.json").status == 403
    assert client.Send("exam", step="watch", answers={}).status == 403
    checkout = json.loads(client.Send("order", amount="0.01").body)["checkout"]["fields"]
    invoice = checkout["InvId"]
    assert checkout["IsTest"] == "1" and checkout["OutSum"] == "99.00"
    assert checkout["SignatureValue"] == hashlib.sha256(f"shop:99.00:{invoice}:test-one".encode()).hexdigest()
    assert client.Send("simulate", success=True).status == 403

    with pytest.raises(Refused):
        merchant.Simulate({})

    def Signed(number, amount):
        """Sign independent callback vectors like the test provider."""

        signature = hashlib.sha256(f"{amount}:{number}:test-two".encode()).hexdigest().upper()

        return dict(InvId=number, OutSum=amount, SignatureValue=signature)

    valid = Signed(invoice, "99.000000")

    for bad in [dict(valid, SignatureValue="0"*64), Signed(invoice, "1.00"), Signed("1", "99"),
                Signed(invoice, "99.000001"), dict(valid, Shp_x="other")]:
        assert client.Confirm(bad).status == 403
        assert client.Send(FILE).status == 403

    assert client.api.Handle("GET", "/success", {}).status == 404
    assert json.loads(client.Send("status").body)["status"] == "pending"
    assert client.api.Handle("POST", "/api/result", {}, (urlencode(valid)+"&InvId=1").encode()).status == 403

    with ThreadPoolExecutor(max_workers=4) as pool:
        replies = list(pool.map(client.Confirm, [valid]*6))

    assert all(r.body == ("OK" + invoice).encode() for r in replies)
    assert len(Export(client.api.db)["orders"]) == 1
    assert client.Send(FILE).status == 200
    assert client.Send("files/watch.json").status == 200
    client.api.db.Run(lambda tx: Revoke(tx, invoice))
    assert client.Confirm(valid).status == 200
    assert client.Send(FILE).status == 403


def test_CourseScopeAndNewEdition(tmp_path):
    """Adding a second course and a new edition requires only author files."""

    source, dist = tmp_path / "courses", tmp_path / "out"
    shutil.copytree(ROOT / "courses", source)
    shutil.copytree(source / "zero", source / "next")
    other = source / "next/course.json"
    Write(other, dict(Read(other), id="next"))
    Build(source, dist, runtime=False)
    path = tmp_path / "test.db"
    first = Client(path, dist)
    key = first.Buy()
    assert first.Send(FILE, "next").status == 403
    device = Client(path, dist)
    assert device.Send("recover", "next", key=key).status == 403
    assert device.Send("recover", key=key).status == 200
    assert device.Send("files/beacon-ru.html").status == 200
    assert key.encode() not in path.read_bytes()
    book = source / "zero/beacon.ipynb"
    book.write_text(book.read_text(encoding="utf-8").replace("A second", "An updated"), encoding="utf-8")
    Build(source, dist, runtime=False)
    assert b"An updated" in device.Send(FILE).body
    rotated = json.loads(device.Send("rotate").body)["key"]
    assert first.Send("recover", key=key).status == 403
    assert first.Send("recover", key=rotated).status == 200
    device.headers["origin"] = "https://unrelated.example"
    assert device.Send("rotate").status == 403


def test_CleanRestoreAfterRefund(tmp_path):
    """Overlay later refunds on an older snapshot, discarding active sessions."""

    path = tmp_path / "old.db"
    first, second = Client(path), Client(path)
    active, refunded = first.Buy(), second.Buy()
    before = Export(first.api.db)
    assert active not in json.dumps(before)
    assert first.Send(FILE).status == second.Send(FILE).status == 200
    invoice = next(o["id"] for o in before["orders"] if o["hash"] == hashlib.sha256(refunded.encode()).hexdigest())
    first.api.db.Run(lambda tx: Revoke(tx, invoice))
    ledger = {o["id"]: o for o in Export(first.api.db)["orders"]}
    fresh = Client(tmp_path / "new.db")

    with pytest.raises(ValueError):
        fresh.api.db.Run(lambda tx: Restore(tx, before, {}))

    fresh.api.db.Run(lambda tx: Restore(tx, before, ledger))
    fresh.headers = first.headers.copy()
    assert fresh.Send(FILE).status == 403
    assert fresh.Send("recover", key=refunded).status == 403
    assert fresh.Send("recover", key=active).status == 200
    assert fresh.Send(FILE).status == 200

    with pytest.raises(ValueError):
        fresh.api.db.Run(lambda tx: Restore(tx, before, ledger))


def test_AllowlistAndExam(tmp_path):
    """Exercise the actual staged publication, not an author-side fixture."""

    author = ROOT / "courses/zero/beacon.ipynb"
    nbformat.validate(nbformat.read(author, as_version=4))
    paid = DIST / "paid/zero"
    assert {p.name for p in paid.iterdir()} == {
        "beacon-en.html", "beacon-ru.html", "beacon-en.ipynb", "beacon-ru.ipynb",
        "beacon.svg", "beacon.json", "watch.json",
    }
    public = DIST / "public"
    assert not list(public.rglob("*.ipynb"))
    assert not list(public.rglob("watch*"))

    for folder in (public, paid):
        for file in folder.iterdir():
            if file.suffix in (".bin", ".webp", ".woff2"):
                continue

            text = file.read_text(encoding="utf-8")
            assert not any(token in text for token in (
                "AUTHOR_ONLY_TRACE", "PRIVATE_TEACHER_NOTE", "PRIVATE_CHECK",
                "AUTHOR_OUTPUT", "return sum(values) / len(values)", '"answer":', '"6.5"',
            ))

    for lang in ("en", "ru"):
        student = nbformat.read(paid / f"beacon-{lang}.ipynb", as_version=4)
        nbformat.validate(student)
        assert [c.id for c in student.cells] == [lang, "data", "edit"]
        assert all(not c.metadata and not c.get("outputs") for c in student.cells)

    client = Client(tmp_path / "test.db")
    client.Buy()
    assert client.Send("files/beacon.ipynb").status == 403
    assert client.Send("files/server.json").status == 403
    assert client.Send("exam", step="watch", answers={"units": "count", "shift": "NaN"}).status == 403
    result = client.Send("exam", step="watch", answers={"units": "peak", "shift": "0"})
    assert set(json.loads(result.body)) == {"score", "threshold", "total", "review", "passed"}
    assert b"count" not in result.body and b"6.5" not in result.body
    assert "answers" not in json.dumps(Export(client.api.db))


def test_PublisherRefusesUnknownFields(tmp_path):
    """Do not propagate an author's extra secret to public files."""

    source = tmp_path / "sources"
    shutil.copytree(ROOT / "courses", source)
    path = source / "zero/course.json"
    Write(path, dict(Read(path), solution="never ship"))

    with pytest.raises(ValueError):
        Build(source, tmp_path / "dist", runtime=False)

    assert not (tmp_path / "dist").exists()


def test_UnreachableQuestionBlocksPublish(tmp_path):
    """An author mistake must not make independent completion impossible."""

    source = tmp_path / "sources"
    shutil.copytree(ROOT / "courses", source)
    path = source / "zero/watch.json"
    spec = Read(path)
    spec["questions"][0]["answer"] = "missing-option"
    Write(path, spec)

    with pytest.raises(ValueError, match="Unreachable choice"):
        Build(source, tmp_path / "dist", runtime=False)
