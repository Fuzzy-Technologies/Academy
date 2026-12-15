"""Exercise the API Gateway envelope without pretending to contact Yandex Cloud."""

import base64
import hashlib
import json
from urllib.parse import urlencode
from zipfile import ZipFile

import pytest

from academy import cloud
from academy.api import MAX_BODY, Json, Session
from academy.build import DIST, ROOT, Read
from academy.package import Package, StageRoutes
from academy.store import SQLite

ORIGIN = "https://synthetic.apigw.yandexcloud.net"


def test_EnvelopeAndFailures(monkeypatch):
    """Preserve callback and cookie bytes. Fail closed on backend errors."""

    class Recorder:
        """Check the transport alone without emulating payment verification."""

        def Handle(self, method, path, headers, raw):
            """Capture the exact payload received by the domain layer."""

            assert method == "POST" and path == "/api/result"
            assert headers == {"x-probe": "request"} and raw == b"InvId=5"
            reply = Json(accepted=True)
            reply.headers["Set-Cookie"] = "test=1; Secure"

            return reply

    monkeypatch.setattr(cloud, "Service", Recorder)
    event = {"httpMethod": "POST", "headers": {"X-Probe": "request", "X-Academy-Preview": "synthetic"},
             "path": "/api/result",
             "isBase64Encoded": True, "body": base64.b64encode(b"InvId=5").decode()}
    result = cloud.Handler(event, None)
    assert result["statusCode"] == 200 and result["headers"]["Set-Cookie"].endswith("Secure")
    assert result["headers"]["Cache-Control"] == "no-store"
    assert cloud.Handler({"path": "/fail", "httpMethod": "GET"}, None)["headers"]["Location"] == "/#fail"
    assert cloud.Handler({"path": "/success", "httpMethod": "POST"}, None)["statusCode"] == 303
    assert cloud.Handler({}, None)["statusCode"] == 503


def test_FunctionAllowlist():
    """Neither learner nor author files belong in the private function archive."""

    Package()

    with ZipFile(DIST / "authorizer.zip") as bundle:
        assert bundle.namelist() == ["index.py"]
        assert bundle.read("index.py") == (ROOT / "academy" / "authorizer.py").read_bytes()

    with ZipFile(DIST / "function.zip") as bundle:
        assert set(bundle.namelist()) == {
            "academy/__init__.py", "academy/api.py", "academy/payments.py",
            "academy/cloud.py", "academy/recovery.py", "index.py", "server.json", "requirements.txt",
        }


def test_StageRoutes(tmp_path):
    """Keep the loopback simulator and wildcard operations off the test gateway."""

    Package()
    routes = Read(DIST / "gateway.json")
    expected = {"/api/result": ["post"], "/success": ["get", "post"], "/fail": ["get", "post"]}

    for action in ("status", "order", "recover", "rotate", "load", "save", "mail", "verify", "unlink", "exam"):
        expected["/api/zero/" + action] = ["post"]

    for file in (DIST / "paid/zero").iterdir():
        expected["/api/zero/files/" + file.name] = ["get"]

    assert routes == expected
    assert not (DIST / "public/gateway.json").exists()
    free = StageRoutes([{"id": "second", "access": "free"}], tmp_path)
    assert set(free) == {"/api/second/exam", "/api/second/status", "/api/result", "/success", "/fail"}

    with pytest.raises(ValueError, match="Course 0"):
        StageRoutes([{"id": "another", "access": "paid", "price": "10.00"}], tmp_path)

    (tmp_path / "zero").mkdir()
    (tmp_path / "zero/{path+}").touch()

    with pytest.raises(ValueError, match="artifact"):
        StageRoutes([{"id": "zero", "access": "demo", "price": "10.00"}], tmp_path)


def test_PostboxAdapter(monkeypatch):
    """Test the outgoing request contract with an in-memory stand-in for Postbox."""

    import sys
    from types import SimpleNamespace

    from academy.recovery import Message

    sent = []

    def Post(url, **options):
        """Capture the outgoing envelope without sending email."""

        sent.append((url, options))

        return SimpleNamespace(status_code=200)

    monkeypatch.setitem(sys.modules, "requests", SimpleNamespace(post=Post))
    monkeypatch.setenv("ACADEMY_SENDER", "academy@example.test")

    for lang in ("ru", "en"):
        cloud.Postbox(Message("test@example.test", "abc", lang, lang == "ru"),
                      SimpleNamespace(token={"access_token": lang}))
        url, request = sent[-1]
        assert url == "https://postbox.cloud.yandex.net/v2/email/outbound-emails"
        assert request["headers"] == {"X-YaCloud-SubjectToken": lang}
        assert request["allow_redirects"] is False
        assert request["json"]["Destination"] == {"ToAddresses": ["test@example.test"]}
        message = request["json"]["Content"]["Simple"]
        assert message["Body"]["Text"]["Data"].startswith("abc\n")
        assert ("Подтвердите" if lang == "ru" else "Recover") in message["Subject"]["Data"]


def test_TransactionBoundaries():
    """Reject truncated exports, commit successful reads and roll back failed work."""

    from types import SimpleNamespace
    from unittest.mock import Mock

    session = Mock()
    transaction = session.transaction.return_value
    pool = Mock()
    pool.retry_operation_sync.side_effect = lambda operation: operation(session)
    database = cloud.Ydb.__new__(cloud.Ydb)
    database.pool = pool
    row = SimpleNamespace(v='{"id":"sample"}')
    result = SimpleNamespace(rows=[row], truncated=False)
    transaction.execute.return_value = [result]
    assert database.Run(lambda tx: tx.Get("o:sample")) == {"id": "sample"}
    transaction.commit.assert_called_once()
    transaction.rollback.assert_not_called()
    database.Run(lambda tx: tx.Put("o:sample", {"id": "sample"}))
    assert transaction.execute.call_args.args[1]["$k"] == "o:sample"
    database.Run(lambda tx: tx.Put("r:expired", None))
    assert "DELETE FROM records WHERE k=$k" in session.prepare.call_args.args[0]
    assert transaction.execute.call_args.args[1] == {"$k": "r:expired"}
    result.rows = []
    assert database.Run(lambda tx: tx.Get("absent")) is None
    result.rows = [row] * 500
    assert len(database.Run(lambda tx: tx.Orders())) == 500

    for result.truncated, count in ((True, 1), (False, 501)):
        result.rows = [row] * count
        transaction.reset_mock()

        with pytest.raises(ValueError, match="paginated"):
            database.Run(lambda tx: tx.Orders())

        transaction.rollback.assert_called_once()
        transaction.commit.assert_not_called()


@pytest.fixture(name="stage")
def Stage(tmp_path, monkeypatch):
    """Use a disposable database and synthetic merchant, never a cloud SDK."""

    monkeypatch.chdir(DIST)
    monkeypatch.setenv("ACADEMY_ORIGIN", ORIGIN)
    monkeypatch.setenv("ACADEMY_CHECKOUT", "robokassa-test")
    monkeypatch.setenv("ACADEMY_YDB", "stub")
    monkeypatch.setenv("ROBO_TEST_LOGIN", "shop")
    monkeypatch.setenv("ROBO_TEST_FIRST", "test-one")
    monkeypatch.setenv("ROBO_TEST_SECOND", "test-two")
    monkeypatch.delenv("ACADEMY_SENDER", raising=False)
    monkeypatch.delenv("ACADEMY_ORDER_DIGEST", raising=False)
    monkeypatch.setattr(cloud, "Ydb", lambda endpoint: SQLite(tmp_path / "stage.db"))
    cloud.Service.cache_clear()

    try:
        yield dict(path="/api/zero/order", httpMethod="POST", body="{}",
                   headers={"content-type": "application/json", "origin": ORIGIN})

    finally:
        cloud.Service.cache_clear()


def test_CloudCheckoutRequiresInvitation(stage):
    """Fail closed on an enabled test function without the private stage invitation."""

    assert cloud.Handler(stage, None)["statusCode"] == 403
    assert not cloud.Service().db.Run(lambda tx: tx.Orders())


def test_GatewaySizeLimit(monkeypatch):
    """Check decoded and encoded limits before any database or merchant initialization."""

    raw = b"x" * MAX_BODY
    assert cloud.RequestBody({"body": raw.decode()}) == raw
    assert cloud.RequestBody({"body": base64.b64encode(raw).decode(), "isBase64Encoded": True}) == raw
    called = []
    monkeypatch.setattr(cloud, "Service", lambda: called.append(True))

    for body, encoded in (("x" * (MAX_BODY + 1), False), ("é" * MAX_BODY, False),
                          (base64.b64encode(raw + b"x").decode(), True), ("!" * (MAX_BODY * 2), True)):
        request = dict(path="/api/result", httpMethod="POST", body=body, isBase64Encoded=encoded)
        response = cloud.Handler(request, None)
        assert response["statusCode"] == 403 and base64.b64decode(response["body"]) == b"{}"

    assert not called


def test_LockedGateway(stage, monkeypatch):
    """Refuse an unapproved environment before opening the database or reading merchant settings."""

    status = dict(stage, path="/api/zero/status")

    for origin in ("https://unconfigured.invalid", "https://academy.example", ORIGIN + "/", ORIGIN + ":443",
                   ORIGIN + ".example", "http://synthetic.apigw.yandexcloud.net", "https://-.apigw.yandexcloud.net"):
        monkeypatch.setenv("ACADEMY_ORIGIN", origin)
        assert cloud.Handler(status, None)["statusCode"] == 503

    monkeypatch.setenv("ACADEMY_ORIGIN", ORIGIN)
    monkeypatch.setenv("ACADEMY_CHECKOUT", "unknown")
    assert cloud.Handler(status, None)["statusCode"] == 503
    monkeypatch.setenv("ACADEMY_CHECKOUT", "disabled")
    monkeypatch.delenv("ROBO_TEST_FIRST")
    monkeypatch.setenv("ACADEMY_ORIGIN", "https://unconfigured.invalid")
    assert cloud.Service().merchant is None
    cloud.Service.cache_clear()
    monkeypatch.setenv("ACADEMY_ORIGIN", ORIGIN)
    result = cloud.Handler(status, None)
    assert result["statusCode"] == 200 and json.loads(base64.b64decode(result["body"])) == {"status": "disabled"}
    assert cloud.Handler(stage, None)["statusCode"] == 403
    assert cloud.Handler(dict(stage, path="/api/result", headers={}), None)["statusCode"] == 403
    assert cloud.Handler(dict(path="/api/zero/files/beacon.json", httpMethod="GET"), None)["statusCode"] == 403
    assert not cloud.Service().db.Run(lambda tx: tx.Orders())


def test_GatewayNotification(stage, monkeypatch, capsys):
    """Check the signed envelope, independent order state and private file before and after confirmation."""

    def Notify(amount="10.00", signature=None, extra=""):
        """Supply a base64-encoded provider form without a learner session or browser origin."""

        signed = signature or hashlib.sha256(f"{amount}:123:test-two".encode()).hexdigest()
        form = urlencode(dict(InvId="123", OutSum=amount, SignatureValue=signed)) + extra
        event = dict(path="/api/result", httpMethod="POST", body=base64.b64encode(form.encode()).decode(),
                     headers={"Content-Type": "application/x-www-form-urlencoded"}, isBase64Encoded=True)

        return cloud.Handler(event, None)

    service = cloud.Service()
    monkeypatch.setattr(service, "read", lambda key: (DIST / "paid" / key).read_bytes())
    order = dict(id="123", amount="10.00", course="zero", mode="local", status="pending")
    service.db.Run(lambda tx: tx.Put("o:123", order))
    assert Notify()["statusCode"] == 403
    order["mode"] = "robokassa-test"
    service.db.Run(lambda tx: tx.Put("o:123", order))
    session = service.db.Run(lambda tx: Session(tx, "__Host-academy-zero", order["id"], Json(), secure=True))
    cookie = session.headers["Set-Cookie"].split(";", 1)[0]
    file = dict(path="/api/zero/files/beacon.json", httpMethod="GET", headers={"Cookie": cookie})

    for path in ("/success", "/fail"):
        assert cloud.Handler(dict(stage, path=path), None)["statusCode"] == 303

    assert Notify(amount="11.00")["statusCode"] == 403
    assert Notify(signature="0" * 64)["statusCode"] == 403
    assert Notify(extra="&InvId=123")["statusCode"] == 403
    assert service.db.Run(lambda tx: tx.Get("o:123")) == order
    assert cloud.Handler(file, None)["statusCode"] == 403
    reply = Notify()
    assert reply["statusCode"] == 200 and base64.b64decode(reply["body"]) == b"OK123"
    assert "Set-Cookie" not in reply["headers"]
    assert service.db.Run(lambda tx: tx.Get("o:123")) == dict(order, status="paid")
    assert cloud.Handler(dict(file, headers={}), None)["statusCode"] == 403
    delivered = cloud.Handler(file, None)
    assert delivered["statusCode"] == 200
    assert base64.b64decode(delivered["body"]) == (DIST / "paid/zero/beacon.json").read_bytes()
    assert capsys.readouterr() == ("", "")
