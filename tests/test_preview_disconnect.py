"""Model an ordinary browser leaving the local preview during a response write."""

import io
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from academy.api import Reply
from academy.serve import Handler


def Dispatch(output, calls):
    """Pass a synthetic request through the local handler once, without starting a service."""

    def Handle(method, *_):
        """Count dispatches independently of response writes."""

        calls.append(method)
        return Reply(b"{}", status=202)

    handler = Handler.__new__(Handler)
    handler.server = SimpleNamespace(app=SimpleNamespace(Handle=Handle))
    handler.request_version = "HTTP/1.1"
    handler.requestline = "POST /api/example/status HTTP/1.1"
    handler.path = "/api/example/status"
    handler.command = "POST"
    handler.headers = {"Content-Length": "2"}
    handler.rfile = io.BytesIO(b"{}")
    handler.wfile = output
    handler.do_POST()


@pytest.mark.windows_acceptance
@pytest.mark.parametrize("fail_at", [1, 2])
@pytest.mark.parametrize("cause", [ConnectionAbortedError, ConnectionResetError, BrokenPipeError])
def test_ClientLeft(fail_at, cause, capsys):
    """Stop writing on disconnect without logging a traceback or replaying the action."""

    output = Mock()
    output.write.side_effect = [None] * (fail_at - 1) + [cause]
    calls = []
    Dispatch(output, calls)
    assert calls == ["POST"] and output.write.call_count == fail_at
    assert capsys.readouterr() == ("", "")


def test_UnexpectedWriteError():
    """Leave other writer failures visible and an intact response unchanged."""

    broken = Mock()
    broken.write.side_effect = [None, OSError]

    with pytest.raises(OSError):
        Dispatch(broken, [])

    output = io.BytesIO()
    Dispatch(output, [])
    headers, body = output.getvalue().split(b"\r\n\r\n")
    assert b" 202 " in headers and b"Content-Length: 2" in headers
    assert body == b"{}"
