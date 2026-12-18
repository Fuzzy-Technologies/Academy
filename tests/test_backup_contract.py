"""Verify synthetic release and order inputs entirely offline with no checkout export."""

import base64
import io
from types import SimpleNamespace
from zipfile import ZipFile

import pyrage
import pytest
from pilot_fixture import SyntheticRelease, SyntheticZip

from academy import package
from academy.backup import SCHEMA, Digest, Encode, Guide, Snapshot, Verify, Versions
from academy.release_check import CheckRelease, Decode

REVISION = "3" * 40
INVOICE = "123456789"


def Paid():
    """Provide one confirmed synthetic order with no usable recovery key."""

    return dict(id=INVOICE, course="zero", amount="10.00", mode="local", status="paid", hash="a" * 64)


def Packet():
    """Provide a synthetic, structurally valid progress envelope."""

    return dict(revision=1, packet=base64.b64encode(b"\x01" + bytes(60)).decode())


def test_OfflineGateway(tmp_path):
    """Require the route manifest regardless of which files mention its name."""

    files = SyntheticRelease()
    files["source/infra/.terraform.lock.hcl"] = b"# synthetic"
    CheckRelease(files)

    paid = tmp_path / "paid"
    (paid / "zero").mkdir(parents=True)

    for path, content in files.items():
        if path.startswith("objects/paid/"):
            (paid / path.removeprefix("objects/paid/")).write_bytes(content)

    courses = Decode(files["objects/public/catalog.json"])
    assert package.StageRoutes(courses, paid) == Decode(files["objects/gateway.json"])

    files.pop("objects/gateway.json")

    with pytest.raises(ValueError, match="gateway"):
        CheckRelease(files)

    files["source/infra/main.tf"] = b"# legacy"

    with pytest.raises(ValueError, match="gateway"):
        CheckRelease(files)


def test_PilotGatewayShape(tmp_path):
    """Cover both pilot labs, a quiz, a free course and a missing exam definition."""

    files = SyntheticRelease()
    routes = Decode(files["objects/gateway.json"])
    config = Decode(files["objects/server.json"])
    intro = dict(id="flash", kind="lesson", text={}, samples=[1])
    config["courses"][0]["steps"] = [intro, dict(id="beacon", kind="lab", has_chart=True),
                                    dict(id="drift", kind="lab", has_chart=True), dict(id="watch", kind="exam")]
    config["courses"].append(dict(id="open", price="0.00", access="free", steps=[intro]))
    config["exams"] = {"zero": {"watch": {}}, "open": {}}
    config["open_exams"] = {"open": {}}
    files["source/courses/open/course.json"] = Encode(config["courses"][1])
    files["objects/public/catalog.json"] = Encode(config["courses"])
    files["objects/public/pulse-zero-flash.svg"] = files["objects/public/pulse-open-flash.svg"] = b"synthetic"
    files["objects/paid/zero/watch.json"] = files["source/courses/zero/watch.json"] = b"{}"

    for path in list(files):
        if "beacon" in path:
            files[path.replace("beacon", "drift")] = files[path]

    paid = tmp_path / "paid"
    (paid / "zero").mkdir(parents=True)

    for path in files:
        if path.startswith("objects/paid/zero/"):
            (paid / path.removeprefix("objects/paid/")).write_bytes(files[path])
            routes["/api/zero/files/" + path.split("/")[-1]] = ["get"]

    assert len(list((paid / "zero").iterdir())) == 13
    routes["/api/open/status"] = routes["/api/open/exam"] = ["post"]
    files["objects/gateway.json"] = Encode(routes)

    assert package.StageRoutes(config["courses"], paid) == routes

    with ZipFile(io.BytesIO(files["objects/function.zip"])) as bundle:
        members = {name: bundle.read(name) for name in bundle.namelist()}

    members["server.json"] = files["objects/server.json"] = Encode(config)
    files["objects/function.zip"] = SyntheticZip(members)
    CheckRelease(files)
    config["exams"]["zero"].pop("watch")
    files["objects/server.json"] = Encode(config)

    with pytest.raises(ValueError, match="exam keys"):
        CheckRelease(files)


@pytest.mark.parametrize("path", [
    "source/infra/main.tf", "objects/paid/zero/beacon-en.ipynb", "source/courses/zero/beacon.ipynb",
    "objects/public/py-pyodide.js-0.bin", "objects/public/app.js", "source/courses/zero/beacon.json",
    "objects/public/runtime.json", "objects/paid/zero/beacon.svg", "objects/public/shop.json",
    "source/academy/authorizer.py", "objects/authorizer.zip", "source/infra/gateway-binding.tf",
    "source/infra/traffic.tf", "source/infra/preview.tf", "source/infra/versions.tf",
    "source/academy/payments.py", "objects/public/upcoming.json", "objects/public/markdown-it.min.js",
    "objects/public/katex.min.js", "objects/public/privacy-ru.html", "objects/public/consent-en.html",
    "objects/public/latin.woff2", "objects/public/sample.webp",
])
def test_MissingReleaseInput(path):
    """Stop when a runtime, author, learner or recovery dependency is missing."""

    files = SyntheticRelease()
    files.pop(path)

    with pytest.raises(ValueError):
        CheckRelease(files)


@pytest.mark.parametrize("path", [
    "source/.env", "source/infra/terraform.tfstate.backup", "source/config/key.pem",
    "source/secret.json", "source/Courses/zero/beacon.json", "source/local.sqlite3",
    "objects/public/server.json", "objects/public/preview.js", "objects/paid/zero/solutions.json",
    "objects/public/beacon-en.html", "objects/public/BEACON.svg",
    "objects/public/materials/zero/beacon.json", "objects/session.json", "unexpected.txt",
])
def test_UnexpectedReleaseInput(path):
    """Refuse extra objects, credential paths, ambiguous Windows names and state files."""

    files = SyntheticRelease()
    files[path] = b"synthetic"

    with pytest.raises(ValueError):
        CheckRelease(files)


@pytest.mark.parametrize("reason", [
    "simulate", "method", "duplicate", "missing", "mail", "save", "server", "source", "module", "entry", "extra", "catalog",
])
def test_MismatchedRelease(reason):
    """Reject undeclared routes, file mismatches and unexpected private configuration."""

    files = SyntheticRelease()
    gateway = "objects/gateway.json"
    routes = Decode(files[gateway])
    archive = "objects/function.zip"

    with ZipFile(io.BytesIO(files[archive])) as bundle:
        members = {name: bundle.read(name) for name in bundle.namelist()}

    if reason in ("simulate", "mail", "save"):
        routes["/api/zero/" + reason] = ["post"]

    elif reason == "method":
        routes["/api/zero/files/beacon.json"] = ["get", "post"]

    elif reason == "missing":
        routes.pop("/api/zero/recover")

    elif reason == "server":
        config = Decode(files["objects/server.json"])
        members["server.json"] = files["objects/server.json"] = Encode(dict(config, password="synthetic"))

    elif reason == "source":
        files["source/academy/cloud.py"] = b"# changed"

    elif reason == "module":
        members.pop("academy/payments.py")

    elif reason == "entry":
        members["index.py"] = b"# changed"

    elif reason == "extra":
        members["private.txt"] = b"synthetic"

    elif reason == "catalog":
        files["objects/public/catalog.json"] = b"[]"

    files[gateway] = Encode(routes)
    files[archive] = SyntheticZip(members)

    if reason == "duplicate":
        files[gateway] = b'{"/fail":[],' + files[gateway][1:]

    with pytest.raises(ValueError):
        CheckRelease(files)


def VerifyRows(snapshot, **changes):
    """Recompute hashes on synthetic records to independently exercise semantic checks."""

    identity = pyrage.x25519.Identity.generate()
    files = SyntheticRelease()
    files.update({"schema.json": Encode(SCHEMA), "data.json": Encode(snapshot), "RECOVERY.md": Guide(REVISION)})
    manifest = dict(format=1, revision=REVISION, orders=len(snapshot["orders"]), sha256=Versions(files),
                    selected={INVOICE: 1})
    files["manifest.json"] = Encode(dict(manifest, **changes))
    data = pyrage.encrypt(SyntheticZip(files), [identity.to_public()])

    return Verify(data, Digest(data), REVISION, str(identity))


def test_VerifiedSelection():
    """Revalidate all fields and revisions independently of the read transaction."""

    consent = dict(version="2026-12-14", confirmed=1)
    order = dict(Paid(), email_tag="b" * 64, email_consent=consent)
    tx = SimpleNamespace(Orders=lambda: [order], Get=lambda key: Packet() if key.startswith("progress:") else None)
    snapshot = Snapshot(tx, {INVOICE: 1})
    assert VerifyRows(snapshot)["orders"] == 1

    for fields in ({"format": True}, {"session": "synthetic"}, {"selected": {INVOICE: True}}, {"orders": 0}):
        with pytest.raises(ValueError):
            VerifyRows(snapshot, **fields)

    with pytest.raises(ValueError):
        VerifyRows(dict(snapshot, session="synthetic"))

    with pytest.raises(ValueError):
        VerifyRows(dict(snapshot, progress={INVOICE: dict(Packet(), packet="AAAA")}))


@pytest.mark.parametrize("changes", [
    {"email": "synthetic@example.test"}, {"session": "synthetic"}, {"hash": "plaintext"},
    {"status": "revoked"}, {"mode": "live"}, {"email_tag": "b" * 64}, {"amount": "11.00"},
    {"email_tag": "b" * 64, "email_consent": {"version": "2026-12-14", "confirmed": 1, "code": "synthetic"}},
])
def test_RejectUnexpectedOrderData(changes):
    """Reject extraneous or malformed fields before encryption and after decryption."""

    order = dict(Paid(), **changes)
    tx = SimpleNamespace(Orders=lambda: [order], Get=lambda key: Packet())

    with pytest.raises(ValueError):
        Snapshot(tx, {})

    with pytest.raises(ValueError):
        VerifyRows(dict(schema=1, orders=[order], progress={INVOICE: Packet()}))


def test_AuthorizerBundle():
    """Only the isolated authorizer from the reviewed checkout may be restored."""

    for members in ({"index.py": b"changed"}, {"index.py": b"# local preview", "extra": b"data"}):
        files = SyntheticRelease()
        files["objects/authorizer.zip"] = SyntheticZip(members)

        with pytest.raises(ValueError, match="authorizer"):
            CheckRelease(files)


def test_CheckStartupDependencies():
    """Reject malformed startup lists or missing active CSS even when the source CSS exists."""

    for name, value in (("upcoming.json", b"{}"), ("style.css", b"changed")):
        files = SyntheticRelease()
        files["objects/public/" + name] = value

        with pytest.raises(ValueError):
            CheckRelease(files)


def test_AttemptConsistency():
    """Stop when a recorded provider attempt cannot be reconciled with exactly one order."""

    provider = dict(Paid(), mode="robokassa-test")

    for rows, marker in (([], True), ([Paid()], True), ([provider], False), ([provider], 1)):
        with pytest.raises(ValueError, match="attempt"):
            Snapshot(SimpleNamespace(Orders=lambda: rows, Get=lambda key: marker), {})

    for marker in (True, None):
        result = Snapshot(SimpleNamespace(Orders=lambda: [provider], Get=lambda key: marker), {})
        assert result["orders"] == [provider]


def test_DuplicateOrderIndex():
    """Stop before two orders can share a recovery index or invoice."""

    for other in (Paid(), dict(Paid(), id="987654321")):
        with pytest.raises(ValueError):
            Snapshot(SimpleNamespace(Orders=lambda: [Paid(), other]), {})
