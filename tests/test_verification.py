"""Check the read-only verification surface using only mock records and local requests."""

from contextlib import closing, contextmanager
from http.client import HTTPConnection
from threading import Thread
from unittest.mock import Mock

import pytest

from academy.verification import VerificationServer

pytestmark = pytest.mark.windows_acceptance
TOKEN = "S" * 41 + "-_"
STATUS = "/verify/" + TOKEN
PDF = b"%PDF-1.7\nSynthetic placeholder"
RECORD = {"title_en": "Lighthouse", "title_ru": "Сигнал маяка", "issued": "2026-01-01",
          "content_version": 1, "assessment_version": 2, "revision": 3, "sha256": "a" * 64}


@contextmanager
def Running(verify, download):
    """Serve on a temporary local port and join the background thread after use."""

    with VerificationServer(0, verify, download) as server:
        worker = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02})
        worker.start()

        try:
            yield server

        finally:
            server.shutdown()
            worker.join(timeout=3)
            assert not worker.is_alive()


def Request(server, path, status, *, method="GET", headers=(), host=True):
    """Assert uniform anti-caching and privacy headers on all paths and response codes."""

    with closing(HTTPConnection("127.0.0.1", server.server_port, timeout=4)) as channel:
        channel.putrequest(method, path, skip_host=not host)

        for name, value in headers:
            channel.putheader(name, value)

        channel.endheaders()

        with channel.getresponse() as response:
            assert response.status == status
            assert "no-store" in response.headers["Cache-Control"]
            assert "noindex" in response.headers["X-Robots-Tag"]
            assert response.headers["Referrer-Policy"] == "no-referrer"
            assert response.headers["X-Content-Type-Options"] == "nosniff"
            assert response.headers["Cross-Origin-Resource-Policy"] == "same-origin"
            policy = response.headers["Content-Security-Policy"]

            for directive in ("default-src 'none'", "style-src 'unsafe-inline'", "img-src data:", "frame-ancestors 'none'"):
                assert directive in policy

            for name in ("Location", "Set-Cookie", "Access-Control-Allow-Origin"):
                assert name not in response.headers

            return response.headers, response.read()


def test_MinimalStatusAndDownload(capsys):
    """Verify a sample, fetch its PDF twice and deny both after withdrawal."""

    verify = Mock(return_value=RECORD)
    download = Mock(return_value=PDF)

    with Running(verify, download) as server:
        assert server.server_address[0] == "127.0.0.1"
        assert server.origin == f"http://127.0.0.1:{server.server_port}"
        private = server.download_url.removeprefix(server.origin)
        headers, body = Request(server, STATUS, 200)
        verify.assert_called_once_with(TOKEN)
        download.assert_not_called()
        assert headers.get_content_type() == "text/html"
        assert "Content-Disposition" not in headers
        assert RECORD["title_ru"] in body.decode() and RECORD["title_en"] in body.decode()
        assert RECORD["sha256"].encode() in body
        assert not any(part in body for part in (private.encode(), TOKEN.encode(), b"<script", b"analytics"))

        for _ in range(2):
            headers, data = Request(server, private, 200)
            assert headers.get_content_type() == "application/pdf"
            assert headers.get_content_disposition() == "attachment"
            assert data == PDF

        assert download.call_count == 2
        verify.assert_called_once_with(TOKEN)
        verify.return_value = None
        download.side_effect = ValueError("private reason")
        _, withdrawn = Request(server, STATUS, 404)
        _, unknown = Request(server, "/verify/" + "u" * 43, 404)
        assert unknown == withdrawn and b"Record unavailable" in unknown
        assert RECORD["sha256"].encode() not in withdrawn
        headers, rejected = Request(server, private, 404)
        assert not rejected and "Content-Disposition" not in headers

    with Running(verify, download) as restarted:
        Request(restarted, private, 404)
        assert download.call_count == 3

    assert capsys.readouterr() == ("", "")


def test_RouteAllowlist(capsys):
    """Keep both callbacks unreachable for invalid targets, hosts and methods."""

    verify, download = Mock(), Mock()

    with Running(verify, download) as server:
        private = server.download_url.removeprefix(server.origin)

        for path in ("/", "/verify", "/verify/", "/download/" + TOKEN, STATUS[:-1], STATUS + "0", STATUS + "/",
                     STATUS + "?view=1", "/verify/%53" + TOKEN[1:], "/verify/" + "!" * 43, private + "?x", private + "/"):
            Request(server, path, 404)

        Request(server, "/" + STATUS, 400)
        Request(server, STATUS, 400, host=False)
        Request(server, STATUS, 400, headers=[("Host", server.authority)])
        Request(server, private, 400, headers=[("Host", "other.invalid")], host=False)
        Request(server, private, 400, headers=[("Transfer-Encoding", "chunked")])
        Request(server, STATUS, 400, headers=[("Content-Length", "1")])

        for method in ("HEAD", "OPTIONS", "POST", "DELETE"):
            headers, _ = Request(server, STATUS, 405, method=method)
            assert headers["Allow"] == "GET"

        verify.assert_not_called()
        download.assert_not_called()

    assert capsys.readouterr() == ("", "")


def test_CallbackFailure(capsys):
    """Withhold private exception details from the response and server output."""

    with Running(Mock(side_effect=RuntimeError("private detail")), Mock()) as server:
        _, body = Request(server, STATUS, 500)
        assert body == b""

    assert capsys.readouterr() == ("", "")
