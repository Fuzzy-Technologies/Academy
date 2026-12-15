"""Test-stage Cloud Functions adapter for API Gateway payload format 1.0."""

import base64
import hmac
import json
import os
import re
from datetime import UTC, datetime, timedelta
from functools import cache
from pathlib import Path

from .api import MAX_BODY, Academy, Reply
from .payments import Digest, Merchant, Refused
from .recovery import Recovery


def Postbox(message, context):
    """Deliver via the per-invocation identity without storing an IAM token."""

    import requests

    if message.lang == "ru":
        title = "Подтвердите почту для восстановления" if message.bind else "Восстановление доступа к курсу"
        note = "Код действует 10 минут. Никому его не сообщайте. Если вы не запрашивали код, удалите письмо."

    else:
        title = "Verify your recovery email" if message.bind else "Recover course access"
        note = "This code expires in 10 minutes. Never share it. Ignore this email if you did not request it."

    content = {"Subject": {"Data": "Academy · " + title, "Charset": "UTF-8"},
               "Body": {"Text": {"Data": message.code + "\n\n" + note, "Charset": "UTF-8"}}}

    try:
        response = requests.post(
            "https://postbox.cloud.yandex.net/v2/email/outbound-emails",
            headers={"X-YaCloud-SubjectToken": context.token["access_token"]},
            json={"FromEmailAddress": os.environ["ACADEMY_SENDER"],
                  "Destination": {"ToAddresses": [message.address]}, "Content": {"Simple": content}},
            allow_redirects=False, timeout=4,
        )

        if response.status_code != 200:
            print("Academy mail delivery failed")

    except requests.RequestException:
        print("Academy mail delivery failed")


class YdbTx:
    """Map the pilot repository to parameterized YQL in one serializable transaction."""

    def __init__(self, session, tx):
        """Keep prepared statements on the current session."""

        self.session = session
        self.tx = tx

    def Get(self, key):
        """Read a single order, key digest index or session."""

        query = self.session.prepare("DECLARE $k AS Utf8; SELECT v FROM records WHERE k=$k;")
        rows = self.tx.execute(query, {"$k": key})[0].rows

        return json.loads(rows[0].v) if rows else None

    def Put(self, key, value):
        """Apply changes inside the transaction, including key rotation."""

        if value is None:
            query = self.session.prepare("DECLARE $k AS Utf8; DELETE FROM records WHERE k=$k;")
            self.tx.execute(query, {"$k": key})

            return

        query = self.session.prepare(
            "DECLARE $k AS Utf8; DECLARE $v AS Utf8; UPSERT INTO records (k,v) VALUES ($k,$v);"
        )
        self.tx.execute(query, {"$k": key, "$v": json.dumps(value)})

    def Page(self, after, end, limit):
        """Read one bounded primary-key range and never advance past a partial result."""

        query = self.session.prepare(
            "DECLARE $after AS Utf8; DECLARE $end AS Utf8; DECLARE $limit AS Uint64; "
            "SELECT k,v FROM records WHERE k>$after AND k<$end ORDER BY k LIMIT $limit;"
        )
        result = self.tx.execute(query, {"$after": after, "$end": end, "$limit": limit})[0]

        if result.truncated or len(result.rows) > limit:
            raise ValueError("Incomplete cleanup page")

        return [(row.k, json.loads(row.v)) for row in result.rows]

    def Orders(self):
        """Fail closed before exceeding the small pilot's snapshot capacity."""

        result = self.tx.execute("SELECT v FROM records WHERE k LIKE 'o:%' LIMIT 501;")[0]

        if result.truncated or len(result.rows) > 500:
            raise ValueError("Use a paginated snapshot export for this database")

        return [json.loads(row.v) for row in result.rows]


class Ydb:
    """Reuse a bounded connection pool across warm invocations."""

    def __init__(self, endpoint):
        """Use workload identity in Cloud Functions, short-lived credentials for operations."""

        import ydb

        self.driver = ydb.Driver(connection_string=endpoint, credentials=ydb.credentials_from_env_variables())
        self.driver.wait(timeout=8, fail_fast=True)
        self.pool = ydb.SessionPool(self.driver, size=2)

    def Run(self, operation):
        """Retry only database work. Do not fetch objects inside a transaction."""

        def Execute(session):
            """Commit explicitly to avoid unfinished transaction logging."""

            tx = session.transaction()

            try:
                result = operation(YdbTx(session, tx))
                tx.commit()

                return result

            except Exception:
                tx.rollback()
                raise

        return self.pool.retry_operation_sync(Execute)


def AuthorizeOrder(slug, course, headers):
    """Allow only an invited browser in the short window for one synthetic order."""

    token = headers.get("x-academy-test", "")
    expected = os.getenv("ACADEMY_ORDER_DIGEST", "")
    start = os.getenv("ACADEMY_ORDER_START", "")

    if (slug != "zero" or course["access"] != "demo" or course["price"] != "10.00"
            or not re.fullmatch("[a-f0-9]{64}", token) or not re.fullmatch("[a-f0-9]{64}", expected)
            or not hmac.compare_digest(Digest(token), expected)
            or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", start)):
        raise Refused

    elapsed = datetime.now(UTC) - datetime.fromisoformat(start)

    if not timedelta(0) <= elapsed < timedelta(minutes=15):
        raise Refused


@cache
def Service():
    """Only serve the test merchant from the read-only, scoped course mount."""

    origin = os.environ["ACADEMY_ORIGIN"]
    mode = os.environ["ACADEMY_CHECKOUT"]

    if mode not in ("disabled", "robokassa-test"):
        raise ValueError("Unsupported stage mode")

    bootstrap = mode == "disabled" and origin == "https://unconfigured.invalid"
    label = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"

    if not bootstrap and not re.fullmatch(rf"https://{label}(?:\.{label})?\.apigw\.yandexcloud\.net", origin):
        raise ValueError("Expected the isolated test gateway")

    config = json.loads(Path("server.json").read_bytes())
    merchant = Merchant.Test() if mode == "robokassa-test" else None
    recovery = None

    if merchant and os.getenv("ACADEMY_SENDER"):
        recovery = Recovery(os.environ["ACADEMY_MAIL_KEY"].encode())

    return Academy(Ydb(os.environ["ACADEMY_YDB"]), config, merchant,
                   lambda key: (Path("/function/storage/paid") / key).read_bytes(), origin, recovery,
                   authorize_order=AuthorizeOrder)


def RequestBody(event):
    """Bound the encoded input before decoding or initializing the application."""

    body = event.get("body") or ""
    encoded = event.get("isBase64Encoded", False)
    limit = ((MAX_BODY + 2) // 3) * 4 if encoded else MAX_BODY

    if not isinstance(body, str) or len(body) > limit:
        raise Refused

    raw = base64.b64decode(body, validate=True) if encoded else body.encode()

    if len(raw) > MAX_BODY:
        raise Refused

    return raw


def Handler(event, context):
    """Do not log transport data or expose internal exceptions."""

    try:
        path = event["path"]
        headers = {k.lower(): v for k, v in (event.get("headers") or {}).items()}
        headers.pop("x-academy-preview", None)
        raw = RequestBody(event)

        if path in ("/success", "/fail") and event["httpMethod"] in ("GET", "POST"):
            reply = Reply(b"", status=303, headers={"Location": "/#" + path[1:]})

        elif path.endswith("/mail"):
            reply = Service().Handle(event["httpMethod"], path, headers, raw,
                                     deliver=lambda message: Postbox(message, context))

        else:
            reply = Service().Handle(event["httpMethod"], path, headers, raw)

    except Refused:
        reply = Reply(b"{}", status=403)

    except Exception:
        reply = Reply(b"{}", status=503)

    return {
        "statusCode": reply.status,
        "headers": {"Content-Type": reply.mime + "; charset=utf-8", "Cache-Control": "no-store",
                    "Referrer-Policy": "no-referrer", "X-Content-Type-Options": "nosniff",
                    "Content-Security-Policy": "default-src 'none'; sandbox", **reply.headers},
        "body": base64.b64encode(reply.body).decode(), "isBase64Encoded": True,
    }
