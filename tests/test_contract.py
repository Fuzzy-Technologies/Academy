"""Payment, delivery, publication, backup and authoring boundaries."""

import base64
import hashlib
import json
import shutil
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlencode

import nbformat
import pytest

from academy.api import Academy
from academy.build import DIST, ROOT, Build, Read, Write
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
    assert checkout["IsTest"] == "1" and checkout["OutSum"] == "10.00"
    assert checkout["SignatureValue"] == hashlib.sha256(f"shop:10.00:{invoice}:test-one".encode()).hexdigest()
    assert client.Send("simulate", success=True).status == 403

    with pytest.raises(Refused):
        merchant.Simulate({})

    def Signed(number, amount):
        """Sign independent callback vectors like the test provider."""

        signature = hashlib.sha256(f"{amount}:{number}:test-two".encode()).hexdigest().upper()

        return dict(InvId=number, OutSum=amount, SignatureValue=signature)

    valid = Signed(invoice, "10.000000")

    for bad in [dict(valid, SignatureValue="0"*64), Signed(invoice, "1.00"), Signed("1", "10"), Signed(invoice, "99.00"),
                Signed(invoice, "10.000001"), dict(valid, Shp_x="other")]:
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
    updated = book.read_text(encoding="utf-8").replace("The list flashes", "The updated list flashes")
    book.write_text(updated, encoding="utf-8")
    Build(source, dist, runtime=False)
    assert b"The updated list flashes" in device.Send(FILE).body
    rotated = json.loads(device.Send("rotate").body)["key"]
    old_index = "r:" + hashlib.sha256(key.encode()).hexdigest()
    assert device.api.db.Run(lambda tx: tx.Get(old_index)) is None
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
    old_index = "r:" + hashlib.sha256(refunded.encode()).hexdigest()
    assert first.api.db.Run(lambda tx: tx.Get(old_index)) is None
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
        "drift-en.html", "drift-ru.html", "drift-en.ipynb", "drift-ru.ipynb", "drift.svg", "drift.json",
    }
    public = DIST / "public"
    assert not list(public.rglob("*.ipynb"))
    assert not list(public.rglob("watch*"))

    for folder in (public, paid):
        for file in folder.iterdir():
            if file.suffix in (".bin", ".webp", ".woff2", ".ico"):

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
    assert client.Send("exam", step="watch", answers={"sensor": "zero", "ten": "NaN", "window": "0.5", "vessel": "x"}).status == 403
    result = client.Send("exam", step="watch", answers={"sensor": "missing", "ten": "0", "window": "0", "vessel": "y"})
    assert set(json.loads(result.body)) == {"score", "threshold", "total", "review", "passed"}
    assert b"zero" not in result.body and b"0.5" not in result.body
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


@pytest.mark.parametrize("defect", ["missing", "correct", "untranslated", "empty", "wrong_type", "duplicate"])
def test_QuizFeedback(tmp_path, defect):
    """Require one distinct bilingual explanation per wrong answer when feedback is supplied."""

    source = tmp_path / "sources"
    shutil.copytree(ROOT / "courses", source)
    path = source / "zero/course.json"
    course = Read(path)
    quiz = course["steps"][0]["quiz"]
    feedback = quiz["feedback"]

    if defect == "missing":
        del feedback["1"]

    elif defect == "correct":
        feedback[quiz["correct"]] = quiz["why"]

    elif defect == "untranslated":
        del feedback["4"]["en"]

    elif defect == "wrong_type":
        feedback["4"] = None

    elif defect == "duplicate":
        feedback["4"]["ru"] = feedback["1"]["ru"]

    else:
        feedback["1"]["en"] = " "

    Write(path, course)

    with pytest.raises(ValueError):
        Build(source, tmp_path / "dist", runtime=False)


@pytest.mark.parametrize("defect", ["missing", "extra", "untranslated", "empty", "wrong_type", "duplicate"])
def test_QuizLabels(tmp_path, defect):
    """Reject ambiguous or incomplete bilingual option labels."""

    source = tmp_path / "sources"
    shutil.copytree(ROOT / "courses", source)
    path = source / "zero/course.json"
    course = Read(path)
    labels = course["steps"][1]["quiz"]["labels"]

    if defect == "missing":
        del labels["0"]

    elif defect == "extra":
        labels["3"] = labels["1"]

    elif defect == "untranslated":
        del labels["1"]["ru"]

    elif defect == "wrong_type":
        labels["1"] = None

    elif defect == "duplicate":
        labels["1"]["ru"] = labels["0"]["ru"]

    else:
        labels["1"]["en"] = " "

    Write(path, course)

    with pytest.raises(ValueError):
        Build(source, tmp_path / "dist", runtime=False)


def test_OverviewMetadata(tmp_path):
    """Derive the public pass mark from the exam and reject incomplete copy."""

    source, dist = tmp_path / "sources", tmp_path / "dist"
    shutil.copytree(ROOT / "courses", source)
    path = source / "zero/course.json"
    exam = source / "zero/watch.json"
    Write(exam, dict(Read(exam), threshold=3))
    Build(source, dist, runtime=False)
    final = Read(dist / "public/catalog.json")[0]["steps"][-1]
    assert final["pass_mark"] == dict(required=3, total=4)
    assert not {"questions", "answer", "review"}.intersection(final)
    valid = Read(path)
    for location, key in ((None, "overview"), (0, "summary")):
        course = Read(path)
        item = course if location is None else course["steps"][location]
        item[key] = {"en": "Incomplete"}
        Write(path, course)
        with pytest.raises(ValueError):
            Build(source, dist, runtime=False)
        Write(path, valid)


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


def test_ThreePublicationModes(tmp_path):
    """Build identical content in every tier. Only the free copy is directly readable."""

    source, dist = tmp_path / "source", tmp_path / "dist"

    for slug in ("free", "paid", "demo"):
        shutil.copytree(ROOT / "courses/zero", source / slug)
        path = source / slug / "course.json"
        Write(path, dict(Read(path), id=slug, access=slug, price="0.00" if slug == "free" else "10.00"))

    Build(source, dist, runtime=False)
    catalog = {c["id"]: c for c in Read(dist / "public/catalog.json")}
    assert "text" not in catalog["paid"]["steps"][1]
    assert "text" in catalog["demo"]["steps"][1] and "text" in catalog["paid"]["steps"][0]
    assert [p.name for p in (dist / "public").rglob("*paid*")] == ["pulse-paid-flash.svg"]
    assert not (dist / "paid/free").exists()

    for locale in ("en", "ru"):
        for lab in ("beacon", "drift"):
            student = dist / "public/materials/free" / f"{lab}-{locale}.ipynb"
            nbformat.validate(nbformat.read(student, as_version=4))
            assert [c["id"] for c in Read(student)["cells"]] == [locale, "data", "edit"]
            assert student.read_bytes() == (dist / "paid/paid" / student.name).read_bytes()

    for path in (dist / "public").rglob("*"):
        if path.is_file() and path.suffix in (".ipynb", ".json", ".html"):
            assert all(value not in path.read_bytes() for value in (b"PRIVATE_", b'"answer":', b"AUTHOR_"))

    client = Client(tmp_path / "tiers.db", dist)
    client.api.read = lambda _: pytest.fail("Free and locked requests must not touch the private mount")
    answers = dict(sensor="zero", ten="2", window="0.5", vessel="x")
    assert json.loads(client.Send("exam", "free", step="watch", answers=answers).body)["passed"]
    assert client.Send("exam", "paid", step="watch", answers=answers).status == 403
    assert client.Send("files/silence.json", "paid").status == 403
    assert client.Send("files/silence.svg", "paid").status == 403

    for action in ("order", "simulate", "rotate", "recover", "mail", "verify", "unlink", "save", "load", FILE):
        assert client.Send(action, "free").status == 403

    assert not Export(client.api.db)["orders"]
    client.api.merchant = None
    assert json.loads(client.Send("status", "demo").body)["status"] == "disabled"
    assert client.Send("order", "demo").status == client.Confirm({}).status == 403
    assert json.loads(client.Send("exam", "free", step="watch", answers=answers).body)["passed"]
    buyer = Client(tmp_path / "tiers.db", dist)
    buyer.Send("order", "paid")
    buyer.Send("simulate", "paid", success=True)
    assert buyer.Send("files/silence.json", "paid").status == 200
    assert buyer.Send("files/silence.svg", "paid").status == 200
    assert buyer.Send("files/drift-ru.ipynb", "demo").status == 403

    path = source / "demo/course.json"

    for mode, price in (("other", "0.00"), ("free", "10.00"), ("paid", "0.00"), ("demo", "0.00")):
        Write(path, dict(Read(path), access=mode, price=price))

        with pytest.raises(ValueError, match="price"):
            Build(source, dist, runtime=False)

        assert Read(dist / "public/catalog.json")[0]["access"] == "demo"


def test_DemoPriceChange(tmp_path):
    """Retry a pending 99 RUB checkout on the new catalog, then preserve paid access."""

    merchant = Merchant("shop", "test-one", "test-two", False)
    path = tmp_path / "demo.db"
    previous = Client(path, merchant=merchant)
    previous.api.courses["zero"]["price"] = "99.00"
    old = json.loads(previous.Send("order").body)["checkout"]["fields"]
    assert old["OutSum"] == "99.00"
    current = Client(path, merchant=merchant)
    current.headers.update(previous.headers)
    assert json.loads(current.Send("status").body)["status"] == "locked"
    fresh = json.loads(current.Send("order").body)["checkout"]["fields"]
    assert fresh["OutSum"] == "10.00" and fresh["IsTest"] == "1"
    assert fresh["InvId"] != old["InvId"]
    assert json.loads(current.Send("order").body)["checkout"]["fields"] == fresh

    paid = Client(tmp_path / "existing.db")
    paid.api.courses["zero"]["price"] = "99.00"
    paid.Buy()
    paid.api.courses["zero"]["price"] = "10.00"
    assert paid.Send(FILE).status == 200 and json.loads(paid.Send("order").body) == {"status": "paid"}


def test_CompletionPolicy(tmp_path):
    """Default to all steps and refuse ambiguous exam-only courses."""

    source, dist = tmp_path / "source", tmp_path / "site"
    shutil.copytree(ROOT / "courses", source)
    path = source / "zero/course.json"
    course = Read(path)
    course.pop("completion")
    Write(path, course)
    Build(source, dist, runtime=False)
    assert Read(dist / "public/catalog.json")[0]["completion"] == "all"

    for policy, steps in (("other", course["steps"]), ("exam", course["steps"][:-1])):
        Write(path, dict(course, completion=policy, steps=steps))

        with pytest.raises(ValueError, match="completion"):
            Build(source, dist, runtime=False)

        assert Read(dist / "public/catalog.json")[0]["completion"] == "all"


def test_LocalMaintenanceBoundaries(tmp_path, monkeypatch, capsys):
    """Refuse an occupied restore target and verify the full local recovery path."""

    import sys

    from academy.maintenance import Main

    def Invoke(path, *args):
        """Run the command with temporary files and no external database."""

        monkeypatch.setattr(sys, "argv", ["maintenance", "--db", str(path), *map(str, args)])
        Main()

    source, dest = tmp_path / "source.db", tmp_path / "copy.db"
    snapshot, ledger = tmp_path / "snapshot.json", tmp_path / "ledger.json"

    with pytest.raises(ValueError, match="Missing pilot"):
        Invoke(source, "export")

    client = Client(source)
    key = client.Buy()
    Invoke(source, "export")
    data = capsys.readouterr().out
    assert key not in data
    order, = json.loads(data)["orders"]
    snapshot.write_text(data, encoding="utf-8")
    Write(ledger, {order["id"]: order})

    with pytest.raises(ValueError, match="new database"):
        Invoke(source, "restore", snapshot, ledger)

    Invoke(dest, "restore", snapshot, ledger)
    restored = Client(dest)
    assert restored.Send("recover", key=key).status == 200
    Invoke(dest, "revoke", order["id"])
    assert restored.Send(FILE).status == 403
    assert client.Send(FILE).status == 200

    with pytest.raises(ValueError, match="confirmed order"):
        Invoke(dest, "revoke", "unknown")


def test_RuntimeIntegrity(tmp_path, monkeypatch):
    """Use the verified local archives and refuse damaged binaries before publication."""

    from academy import build

    def Offline(*args, **kwargs):
        """Fail on any attempt to refetch a cached dependency."""

        pytest.fail("The build must have cached the pinned runtime and font")

    cache = tmp_path / ".cache"
    cache.mkdir()
    target = tmp_path / "runtime"
    target.mkdir()

    for name in ("pyodide.tgz", "fira-code.tgz"):
        shutil.copyfile(ROOT / ".cache" / name, cache / name)

    monkeypatch.setattr(build, "ROOT", tmp_path)
    monkeypatch.setattr(build.urllib.request, "urlopen", Offline)
    build.Runtime(target)
    manifest = Read(target / "runtime.json")
    assert set(manifest) == {"pyodide.js", "pyodide.asm.js", "pyodide.asm.wasm", "pyodide-lock.json", "python_stdlib.zip"}
    assert all(0 < (target / part).stat().st_size <= build.PART for parts in manifest.values() for part in parts)

    for name, message in (("fira-code.tgz", "Fira Code"), ("pyodide.tgz", "Pyodide")):
        (cache / name).write_bytes(b"damaged")

        with pytest.raises(ValueError, match=message):
            build.Runtime(target)


def test_AnnouncementsAreNotProducts(tmp_path):
    """Reject orders, key recovery and file access for every preview ID."""

    from academy.build import Upcoming

    items = Read(DIST / "public/upcoming.json")
    assert [item["id"] for item in items] == ["trading", "algebra", "data", "history"]
    assert [item["id"] for item in items if item["free"]] == ["trading"]
    client = Client(tmp_path / "catalog.db")

    for item in items:
        assert (DIST / "public" / (item["cover"] + ".svg")).is_file()

        for action in ("order", "status", "recover", "exam", FILE):
            assert client.Send(action, item["id"]).status == 404

    for changes in (dict(id="zero"), dict(cover="../server"), dict(related="other"), dict(related="history"),
                    dict(free="yes"), dict(price="10.00"), dict(title={"en": "Only"}), dict(topics=[])):
        with pytest.raises(ValueError):
            Upcoming([dict(items[0], **changes)], client.api.courses)

    assert not Export(client.api.db)["orders"]


def test_NoChartInPrivateLesson(tmp_path):
    """An optional pulse diagram must not leave a phantom protected file route."""

    source, dist = tmp_path / "courses", tmp_path / "site"
    shutil.copytree(ROOT / "courses/zero", source / "zero")
    path = source / "zero/course.json"
    course = dict(Read(path), access="paid")
    course["steps"][1].pop("samples")
    Write(path, course)
    Build(source, dist, runtime=False)
    client = Client(tmp_path / "no-chart.db", dist)
    assert client.Send("files/silence.json").status == 403
    client.Buy()
    assert client.Send("files/silence.json").status == 200
    assert client.Send("files/silence.svg").status == 403
    assert not (dist / "paid/zero/silence.svg").exists()


def test_LocalProgressAndAggregateReport(tmp_path, monkeypatch, paid_navigation):
    """Check the offline admin view and reject server snapshots even with a paid grant."""

    import sys

    from academy import admin

    path = tmp_path / "test.db"
    client = Client(path, paid_navigation)
    packet = base64.b64encode(b"\x01" + b"x"*72).decode()
    assert client.Send("load").status == 403
    assert client.Send("save", revision=0, packet=packet).status == 403
    key = client.Buy()
    invoice = Export(client.api.db)["orders"][0]["id"]

    assert client.Send("save", revision=0, packet=packet).status == 403
    assert client.Send("load").status == 403
    assert client.api.db.Run(lambda tx: tx.Get("progress:" + invoice)) is None
    assert packet not in json.dumps(Export(client.api.db))
    answers = dict(sensor="zero", ten="2", window="0.5", vessel="x")
    assert client.Send("exam", step="watch", answers={}).status == 403
    assert client.Send("exam", step="watch", answers=dict(answers, sensor="missing")).status == 200
    assert client.Send("exam", step="watch", answers=answers).status == 200
    client.api.db.Run(lambda tx: Revoke(tx, invoice))
    assert client.Send("load").status == 403
    assert client.Send("save", revision=1, packet=packet).status == 403

    monkeypatch.setattr(admin, "ROOT", tmp_path)
    before = path.read_bytes()

    for locale in ("en", "ru"):
        monkeypatch.setattr(sys, "argv", ["admin", "--db", str(path), "--lang", locale])
        admin.Main()
        html = (tmp_path / f".local/dashboard-{locale}.html").read_text(encoding="utf-8")
        assert "1 / 2 · 50.0%" in html and "sensor · 1" in html
        assert all(text not in html for text in (packet, invoice, key, "<script", "peak", "6.5"))

    assert before == path.read_bytes()


def test_StaticPublicationBoundary(tmp_path):
    """The release candidate is separate from all synthetic and server-only material."""

    from academy.preview import Static

    site = Static(dist=tmp_path)
    assert (site / ".nojekyll").is_file()
    assert all(c["access"] == "free" for c in Read(site / "catalog.json"))
    assert (site / "Fuzzy-Technologies-Academy.png").read_bytes().startswith(b"\x89PNG")
    assert Read(site / "shop.json") == Read(DIST / "public/shop.json")
    assert not list(site.rglob("*zero*"))
    assert not (site / "lumen.svg").exists()
    assert "auth.robokassa" not in (site / "index.html").read_text(encoding="utf-8")

    for name in ("practice", "preview.js", "server.json", "paid", "admin.py", "dashboard-ru.html", "check.json"):
        assert not list(site.rglob(name))

    source = tmp_path / "input"
    shutil.copytree(ROOT / "courses", source)
    path = source / "zero/course.json"
    Write(path, dict(Read(path), access="paid"))

    with pytest.raises(ValueError, match="Paid input"):
        Static(dist=tmp_path, source=source)

    Write(path, dict(Read(path), access="free", price="0.00"))

    with pytest.raises(ValueError, match="Free exams"):
        Static(dist=tmp_path, source=source)

    course = Read(path)
    course["steps"] = course["steps"][:-1]
    Write(path, course)
    site = Static(dist=tmp_path, source=source)
    assert (site / "materials/zero/beacon-en.ipynb").is_file()
    assert (site / "pulse-zero-flash.svg").is_file()


def test_DocumentEditions(tmp_path):
    """Ensure the legal copy matches the build and every internal document link resolves."""

    import re

    from academy.information import EDITION, PAGES
    from academy.preview import Static

    assert EDITION == "2026-12-19"
    demo = Static(demo=True, dist=tmp_path)
    public = DIST / "public"

    for folder in (demo, public):
        icon = (folder / "favicon.ico").read_bytes()
        assert icon[:4] == b"\x00\x00\x01\x00"
        sizes = {icon[i] or 256 for i in range(6, 6 + 16 * int.from_bytes(icon[4:6], "little"), 16)}
        assert {16, 32, 48, 256} <= sizes
        assert 'rel="icon" type="image/x-icon" href="/favicon.ico"' in (folder / "index.html").read_text("utf-8")
        css = (folder / "style.css").read_bytes()
        stylesheet = f"style-{hashlib.sha256(css).hexdigest()[:16]}.css"
        assert (folder / stylesheet).read_bytes() == css
        assert f'href="/{stylesheet}"' in (folder / "index.html").read_text(encoding="utf-8")

        for lang in ("ru", "en"):
            for name in PAGES:
                markup = (folder / f"{name}-{lang}.html").read_text(encoding="utf-8")
                assert f'<html lang="{lang}"' in markup
                assert f'<time datetime="{EDITION}">' in markup
                assert not any(token in markup for token in ("[server]", "[static]", "/app.js", "/api/", "mailto:"))
                assert not re.search(r"ChatGPT|private preview|draft terms|test server|sales are closed|Academy pilot|"
                                     r"демоверси|пилот[а-я]* Академии|проект условий|тестовый сервер|приём платежей закрыт",
                                     markup, re.I)
                # A verified CSS digest can itself contain a run of twelve digits.
                asset = f'<link rel="stylesheet" href="/{stylesheet}">'
                assert markup.count(asset) == 1
                assert not re.search(r"\d{12}|\]\([a-z]+\)", markup.replace(asset, "", 1))
                assert 'rel="icon" type="image/x-icon" href="/favicon.ico"' in markup
                assert f'href="/{stylesheet}"' in markup
                assert '<script defer src="/shell.js"></script>' in markup
                assert not re.search("самозанят|профессиональный доход|self-employed|оператор|controller", markup, re.I)
                for href in re.findall('href="/([^"?]+)"', markup):
                    path, _, anchor = href.partition("#")
                    destination = folder / path
                    assert destination.is_file()
                    if anchor:
                        assert f'id="{anchor}"' in destination.read_text(encoding="utf-8")

            about = (folder / f"about-{lang}.html").read_text(encoding="utf-8")
            assert ("лично готовит материалы" if lang == "ru" else "Your instructor creates") in about
            assert "Мансура Гильмуллина" not in about and "Mansur Gilmullin" not in about
            policy = (folder / f"privacy-{lang}.html").read_text(encoding="utf-8")
            offer = (folder / f"offer-{lang}.html").read_text(encoding="utf-8")
            assert ("435" in offer) == (lang == "ru")
            assert "human review of support requests" not in policy and "обращения также вручную" not in policy

            if lang == "en":
                assert "Terms for individual course purchases" in offer
                assert "Civil Code" not in offer and "provided for convenience" not in offer
                assert "Do not pay again" in offer and "Russian rubles" in offer
                assert "without giving us your email" in policy
                assert "keeps no server copy" in policy and "one-time code" not in policy
                assert "verified a recovery email" not in offer

            else:
                assert "Для восстановления по ключу почта не нужна" in policy
                assert "не сохраняет копию прогресса" in policy and "одноразовый код" not in policy
                assert "подтвердить адрес почты" not in offer

            assert policy.count('<section id="email-consent"') == 1
            assert f'href="/privacy-{lang}.html#email-consent"' in policy
            assert f"/consent-{lang}.html" not in policy
            redirect = (folder / f"consent-{lang}.html").read_text(encoding="utf-8")
            assert f'content="0;url=/privacy-{lang}.html#email-consent"' in redirect

            assert ("Исполнитель лично" if lang == "ru" else "The instructor personally") in offer
            assert ("Казахстане" if lang == "ru" else "Kazakhstan") in policy

        cards = {item["id"]: item for item in Read(folder / "upcoming.json")}
        history = cards["history"]["description"]
        assert "PDF" in history["en"] and "PDF" in history["ru"]
        assert "verification link" in history["en"] and "ссылкой для проверки" in history["ru"]

        for item in cards.values():
            if item["free"]:
                assert not re.search("certificate|сертификат|badge|бейдж", str(item), re.I)


def test_IsolatedProviderDetails(tmp_path):
    """Assemble a synthetic owner preview without modifying public source or default output."""

    from academy.information import PAGES, Provider
    from academy.preview import Static

    source = tmp_path / "provider.json"
    values = dict(ru="Тестовый Исполнитель", en="Example Provider", tax_id="0" * 12,
                  email="contact@example.test")
    Write(source, values)
    site = Static(demo=True, dist=tmp_path, provider_path=source)

    for locale in ("en", "ru"):
        for slug in PAGES:
            text = (site / f"{slug}-{locale}.html").read_text(encoding="utf-8")
            count = int(slug == "about")
            role = "Исполнитель" if locale == "ru" else "Service provider"
            status = "Самозанятый" if locale == "ru" else "Self-employed"
            assert text.count(f"<span>{role}</span>") == count
            assert text.count(status) == count
            assert "оператор" not in text.lower() and "controller" not in text.lower()
            if slug in ("offer", "privacy"):
                assert f'href="/about-{locale}.html#contacts"' in text
            assert text.count(values[locale]) == count
            assert text.count(values["tax_id"]) == count
            assert text.count("mailto:contact@example.test") == count
            assert "tel:" not in text and "[identity]" not in text
            bottom = text.split("<footer")[1]
            assert bottom.count(f'href="/offer-{locale}.html"') == 1
            assert "provider" not in bottom and "mailto:" not in bottom and "Fuzzy Technologies Academy" not in bottom
            if slug == "about":
                contacts = text.split('id="contacts">')[1].split("</section>")[0]
                assert "Fuzzy Technologies Academy" in contacts and values[locale] in contacts
                assert "mailto:contact@example.test" in contacts and f'href="/offer-{locale}.html"' in contacts
                assert text.index('id="contacts"') < text.index('<a class="btn"')

    index = (site / "index.html").read_text(encoding="utf-8")
    assert values["tax_id"] not in index and "mailto:" not in index and 'class="provider"' not in index

    for changes in (dict(tax_id="12"), dict(en="<tag>"), dict(email="bad"), dict(home="x"),
                    dict(phone="invalid")):
        Write(source, dict(values, **changes))

        with pytest.raises(ValueError):
            Provider(source)

    with pytest.raises(ValueError, match="outside"):
        Provider(ROOT / "web/upcoming.json")

    site = Static(demo=True, dist=tmp_path)
    assert (site / "index.html").read_text(encoding="utf-8") == index

    for file in site.glob("*.html"):
        assert "contact@example.test" not in file.read_text(encoding="utf-8")


def test_OneStageOrderAcrossClients(tmp_path, monkeypatch):
    """Use one expiring invitation, including after a retry, restart or restored order."""

    from datetime import UTC, datetime, timedelta

    from academy import cloud

    token = "b" * 64
    merchant = Merchant("shop", "test-one", "test-two", False)
    now = datetime.now(UTC)
    path = tmp_path / "stage.db"

    def Invite():
        """Use independent services and cookie jars against the same stage database."""

        device = Client(path, merchant=merchant)
        device.api.authorize_order = cloud.AuthorizeOrder
        device.headers["x-academy-test"] = token

        return device

    def Window(minutes):
        """Set a synthetic start time independently of the workstation time zone."""

        start = (now + timedelta(minutes=minutes)).strftime("%Y-%m-%dT%H:%M:%SZ")
        monkeypatch.setenv("ACADEMY_ORDER_START", start)

    monkeypatch.delenv("ACADEMY_ORDER_START", raising=False)
    monkeypatch.setenv("ACADEMY_ORDER_DIGEST", hashlib.sha256(token.encode()).hexdigest())
    first = Invite()
    assert first.Send("order").status == 403

    for offset in (-16, 5):
        Window(offset)
        assert first.Send("order").status == 403

    Window(-1)
    first.headers.pop("x-academy-test")
    assert first.Send("order").status == 403
    first.headers["x-academy-test"] = "a" * 64
    assert first.Send("order").status == 403
    first.headers["x-academy-test"] = token
    first.api.courses["zero"]["price"] = "11.00"
    assert first.Send("order").status == 403
    assert not Export(first.api.db)["orders"]

    clients = [Invite() for _ in range(8)]

    with ThreadPoolExecutor(max_workers=8) as pool:
        replies = list(pool.map(lambda device: device.Send("order"), clients))

    assert sorted(reply.status for reply in replies) == [200] + [403] * 7
    winner = clients[next(i for i, reply in enumerate(replies) if reply.status == 200)]
    assert winner.Send("order").status == 403
    assert Invite().Send("order").status == 403
    order, = Export(winner.api.db)["orders"]
    assert order["amount"] == "10.00" and order["mode"] == "robokassa-test"
    assert winner.Send(FILE).status == 403
    Window(-20)
    invoice = order["id"]
    signature = hashlib.sha256(f"10.00:{invoice}:test-two".encode()).hexdigest()
    form = dict(InvId=invoice, OutSum="10.00", SignatureValue=signature)
    assert winner.Confirm(form).body == ("OK" + invoice).encode()
    assert winner.Send(FILE).status == 200
    assert winner.Confirm(form).body == ("OK" + invoice).encode()
    winner.api.db.Run(lambda tx: Revoke(tx, invoice))
    Window(-1)
    assert Invite().Send("order").status == 403
    winner.api.db.Run(lambda tx: tx.Put("stage:ordered", None))
    assert Invite().Send("order").status == 403
    assert len(Export(winner.api.db)["orders"]) == 1
    assert token.encode() not in path.read_bytes()


def test_OneApprovedTestHandoff(tmp_path, monkeypatch):
    """Only an independently authorized handoff can resume the same pending Test invoice."""

    from datetime import UTC, datetime, timedelta

    from academy.cloud import AuthorizeOrder
    from academy.maintenance import TestPhase
    from academy.payments import Digest

    path = tmp_path / "handoff.db"
    merchant = Merchant("shop", "test-one", "test-two", False)
    invitation, proof = "a" * 64, "b" * 64
    start = datetime.now(UTC)
    monkeypatch.setenv("ACADEMY_ORDER_START", start.strftime("%Y-%m-%dT%H:%M:%SZ"))
    monkeypatch.setenv("ACADEMY_ORDER_DIGEST", Digest(invitation))

    def Browser():
        """Create a fresh Test client with no existing browser state."""

        device = Client(path, merchant=merchant)
        device.api.authorize_order = AuthorizeOrder
        device.headers.update({"x-academy-test": invitation, "x-academy-resume": proof})

        return device

    original = Browser()
    run = original.api.db.Run
    assert original.Send("order").status == 403
    assert run(TestPhase) == "empty"
    del original.headers["x-academy-resume"]
    first = original.Send("order")
    invoice = json.loads(first.body)["checkout"]["fields"]["InvId"]
    snapshot = Export(original.api.db)
    assert Browser().Send("order").status == 403
    approval = dict(invoice=invoice, digest=Digest(f"resume:{invoice}:{invitation}:{proof}"))
    run(lambda tx: tx.Put("handoff:zero", approval))
    assert original.Send("order").status == 403
    assert Browser().Send("order", amount="10.00").status == 403
    expired = (start - timedelta(minutes=16)).strftime("%Y-%m-%dT%H:%M:%SZ")
    monkeypatch.setenv("ACADEMY_ORDER_START", expired)
    assert Browser().Send("order").status == 403
    monkeypatch.setenv("ACADEMY_ORDER_START", start.strftime("%Y-%m-%dT%H:%M:%SZ"))

    for field in ("x-academy-test", "x-academy-resume"):
        invalid = Browser()
        invalid.headers[field] = "c" * 64
        assert invalid.Send("order").status == 403

    for key, invalid_value in (("stage:ordered", None), ("o:other", {}), ("r:other", invoice),
                               ("o:" + invoice, dict(snapshot["orders"][0], status="paid")),
                               ("o:" + invoice, dict(snapshot["orders"][0], amount="10.01"))):
        previous = run(lambda tx: tx.Get(key))
        run(lambda tx: tx.Put(key, invalid_value))
        assert Browser().Send("order").status == 403
        run(lambda tx: tx.Put(key, previous))

    clients = [Browser() for _ in range(8)]

    with ThreadPoolExecutor(max_workers=8) as pool:
        replies = list(pool.map(lambda device: device.Send("order"), clients))

    assert sorted(reply.status for reply in replies) == [200] + [403] * 7
    index = next(i for i, reply in enumerate(replies) if reply.status == 200)
    assert replies[index].body == first.body
    assert replies[index].headers["Set-Cookie"] != first.headers["Set-Cookie"]
    assert Export(original.api.db) == snapshot and run(TestPhase) == "pending"
    assert Browser().Send("order").status == 403
    winner = clients[index]
    del winner.headers["x-academy-resume"]
    assert winner.Send(FILE).status == 403
    form = dict(InvId=invoice, OutSum="10.00", SignatureValue=Digest(f"10.00:{invoice}:test-two"))
    assert winner.Confirm(form).status == 200
    assert winner.Send(FILE).status == 200
    assert Browser().Send("order").status == 403
    assert run(TestPhase) == "confirmed"
    assert proof.encode() not in path.read_bytes()
