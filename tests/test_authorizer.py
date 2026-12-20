"""Use only synthetic passes, explicit UTC times and local function events."""

import hashlib
import os
from datetime import UTC, datetime, timedelta
from unittest.mock import patch

from academy import authorizer

PASS = hashlib.sha256(b"synthetic preview").hexdigest()
HEADER = "X-Academy-Preview"
EVENT = {"headers": {HEADER: PASS}}
BEGIN = datetime(2030, 1, 1, tzinfo=UTC)
CONFIG = {
    "ACADEMY_PREVIEW_DIGEST": hashlib.sha256(PASS.encode()).hexdigest(),
    "ACADEMY_PREVIEW_START": "2030-01-01T00:00:00Z",
    "ACADEMY_PREVIEW_END": "2030-01-01T00:45:00Z",
}


def test_PreviewWindow(capsys):
    """Recheck the same event at both boundaries without returning credentials or context."""

    with patch.dict(os.environ, CONFIG, clear=True), patch.object(authorizer, "datetime", wraps=datetime) as clock:
        for offset, expected in [(-1, False), (0, True), (2699, True), (2700, False)]:
            clock.now.return_value = BEGIN + timedelta(seconds=offset)
            assert authorizer.Handler(EVENT, None) == {"isAuthorized": expected}
            clock.now.assert_called_with(UTC)

    assert capsys.readouterr() == ("", "")


def test_PreviewInput():
    """Never infer preview access from cookies, order invitations, query strings or ambiguous values."""

    with patch.dict(os.environ, CONFIG, clear=True), patch.object(authorizer, "datetime", wraps=datetime) as clock:
        clock.now.return_value = BEGIN
        assert authorizer.Handler({"headers": {HEADER.lower(): PASS}}, None) == {"isAuthorized": True}

        for headers in (None, {}, [], {"X-Academy-Test": PASS}, {HEADER: PASS, HEADER.lower(): PASS},
                        {HEADER: PASS + "," + PASS}, {HEADER: [PASS]}, {HEADER: None}, {HEADER: PASS.upper()},
                        {HEADER: PASS + " "}, {HEADER: "0" * 64}, {HEADER: PASS[:-1]}):
            event = {"headers": headers, "cookies": {HEADER: PASS}, "queryStringParameters": {HEADER: PASS}}
            assert authorizer.Handler(event, None) == {"isAuthorized": False}

        for malformed in (None, [], {}):
            assert authorizer.Handler(malformed, None) == {"isAuthorized": False}


def test_PreviewConfiguration():
    """Reject missing, malformed, reversed and excessive windows even with the correct pass."""

    with patch.object(authorizer, "datetime", wraps=datetime) as clock:
        clock.now.return_value = BEGIN

        for override in (
            {"ACADEMY_PREVIEW_DIGEST": ""},
            {"ACADEMY_PREVIEW_DIGEST": PASS},
            {"ACADEMY_PREVIEW_START": "2030-01-01T00:00:00+00:00"},
            {"ACADEMY_PREVIEW_START": "2030-02-31T00:00:00Z"},
            {"ACADEMY_PREVIEW_END": "2030-01-01T00:45:01Z"},
            {"ACADEMY_PREVIEW_END": "2030-01-01T00:00:00Z"},
            {"ACADEMY_PREVIEW_END": "2029-12-31T23:59:59Z"},
        ):
            with patch.dict(os.environ, CONFIG | override, clear=True):
                assert authorizer.Handler(EVENT, None) == {"isAuthorized": False}

        for missing in CONFIG:
            with patch.dict(os.environ, {k: v for k, v in CONFIG.items() if k != missing}, clear=True):
                assert authorizer.Handler(EVENT, None) == {"isAuthorized": False}
