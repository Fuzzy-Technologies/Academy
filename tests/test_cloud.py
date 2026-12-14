"""Exercise the API Gateway envelope without pretending to contact Yandex Cloud."""

import base64
from zipfile import ZipFile

from academy import cloud
from academy.api import Json
from academy.build import DIST
from academy.package import Package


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
    event = {"httpMethod": "POST", "headers": {"X-Probe": "request"}, "path": "/api/result",
             "isBase64Encoded": True, "body": base64.b64encode(b"InvId=5").decode()}
    result = cloud.Handler(event, None)
    assert result["statusCode"] == 200 and result["headers"]["Set-Cookie"].endswith("Secure")
    assert result["headers"]["Cache-Control"] == "no-store"
    assert cloud.Handler({"path": "/fail"}, None)["headers"]["Location"] == "/#fail"
    assert cloud.Handler({"path": "/success"}, None)["statusCode"] == 303
    assert cloud.Handler({}, None)["statusCode"] == 503


def test_FunctionAllowlist():
    """Neither learner nor author files belong in the private function archive."""

    Package()

    with ZipFile(DIST / "function.zip") as bundle:
        assert set(bundle.namelist()) == {
            "academy/__init__.py", "academy/api.py", "academy/payments.py",
            "academy/cloud.py", "academy/recovery.py", "index.py", "server.json", "requirements.txt",
        }


def test_PostboxAdapter(monkeypatch):
    """Test the outgoing request contract with an in-memory stand-in for Postbox."""

    import sys
    from types import SimpleNamespace
    from academy.recovery import Message

    sent = []

    def Post(url, **options):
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
