"""Stateless API Gateway authorizer for an isolated, short-lived preview."""

import hashlib
import hmac
import os
import re
from datetime import UTC, datetime, timedelta

HEX = re.compile(r"[0-9a-f]{64}")
STAMP = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z")


def Allowed(event: dict, now: datetime) -> bool:
    """Require one exact header and a bounded UTC interval on every invocation."""

    headers = event["headers"]

    if not isinstance(headers, dict):
        return False

    values = [value for name, value in headers.items() if name.lower() == "x-academy-preview"]
    digest = os.environ["ACADEMY_PREVIEW_DIGEST"]
    start = os.environ["ACADEMY_PREVIEW_START"]
    end = os.environ["ACADEMY_PREVIEW_END"]

    if (len(values) != 1 or not HEX.fullmatch(values[0]) or not HEX.fullmatch(digest)
            or not STAMP.fullmatch(start) or not STAMP.fullmatch(end)):
        return False

    begin, stop = datetime.fromisoformat(start), datetime.fromisoformat(end)

    return (begin <= now < stop and stop - begin <= timedelta(minutes=45)
            and hmac.compare_digest(hashlib.sha256(values[0].encode("ascii")).hexdigest(), digest))


def Handler(event, context):
    """Return only the gateway decision, including for malformed input or configuration."""

    try:
        allowed = Allowed(event, datetime.now(UTC))

    except (AttributeError, KeyError, TypeError, ValueError):
        allowed = False

    return {"isAuthorized": allowed}
