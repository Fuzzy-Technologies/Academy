"""One course entitlement per purchase, with no learner profile or score log."""

import base64
import json
import re
import secrets
import time
from dataclasses import dataclass, field
from decimal import Decimal
from http.cookies import SimpleCookie
from urllib.parse import parse_qs

from .payments import Digest, Refused
from .recovery import AllowGrant, ClearPending, Maintain

TTL = 30 * 86400
MAX_BODY = 16 * 1024
TYPES = {"ico": "image/x-icon", "json": "application/json", "ipynb": "application/x-ipynb+json",
         "html": "text/html", "svg": "image/svg+xml", "js": "text/javascript",
         "css": "text/css", "bin": "application/octet-stream", "woff2": "font/woff2",
         "webp": "image/webp", "png": "image/png", "txt": "text/plain"}


@dataclass
class Reply:
    """Transport-independent HTTP response."""

    body: bytes
    mime: str = "application/json"
    status: int = 200
    headers: dict = field(default_factory=dict)


def Json(**fields):
    """Encode only explicitly selected fields."""

    return Reply(json.dumps(fields).encode())


def Session(tx, name, invoice, reply, secure):
    """Issue a fresh random session, including upon recovery on another device."""

    token = secrets.token_urlsafe(32)
    tx.Put("s:" + Digest(token), {"order": invoice, "expires": int(time.time()) + TTL})
    cookie = f"{name}={token}; HttpOnly; SameSite=Lax; Path=/; Max-Age={TTL}"
    reply.headers["Set-Cookie"] = cookie + ("; Secure" if secure else "")

    return reply


def Grade(questions, exam, answers, record=None):
    """Return a score and topics to revisit, never expected answers."""

    if not isinstance(answers, dict) or set(answers) != set(questions):
        raise Refused

    review = []
    missed = []
    score = 0

    for question in exam["questions"]:
        key = question["id"]
        expected, topic = questions[key]
        given = answers[key]

        if not isinstance(given, str):
            raise Refused

        if question["kind"] == "number":
            if not re.fullmatch(r"-?[0-9]{1,12}([.,][0-9]{1,8})?", given):
                raise Refused

            correct = Decimal(given.replace(",", ".")) == Decimal(expected)

        else:
            correct = given in question["options"] and given == expected

        if correct:
            score += 1

        else:
            review.append(topic)
            missed.append(key)

    if record:
        record(score >= exam["threshold"], missed)

    return Json(score=score, threshold=exam["threshold"], total=len(questions),
                passed=score >= exam["threshold"], review=list(dict.fromkeys(review)))


def RecordExam(tx, course, step, passed, missed):
    """Keep anonymous counters only for fully graded submissions."""

    key = f"stats:{course}:{step}"
    stats = tx.Get(key) or {"attempts": 0, "passes": 0, "misses": {}}
    stats["attempts"] += 1
    stats["passes"] += int(passed)

    for question in missed:
        stats["misses"][question] = stats["misses"].get(question, 0) + 1

    tx.Put(key, stats)


def Progress(tx, invoice, action, payload):
    """Store an opaque client-encrypted packet with optimistic concurrency."""

    key = "progress:" + invoice
    current = tx.Get(key) or {"revision": 0}

    if action == "load" and not payload:
        return Json(**current)

    if (action != "save" or set(payload) != {"revision", "packet"}
            or type(payload["revision"]) is not int or not isinstance(payload["packet"], str)):
        raise Refused

    packet = base64.b64decode(payload["packet"], validate=True)

    if not 46 <= len(packet) <= 11500 or packet[0] != 1:
        raise Refused

    if current["revision"] != payload["revision"]:
        return Json(conflict=True)

    revision = current["revision"] + 1
    tx.Put(key, {"revision": revision, "packet": payload["packet"]})

    return Json(revision=revision)


class Academy:
    """Apply identical access rules in the local server and Cloud Functions."""

    def __init__(self, store, config, merchant, read, origin, recovery=None, deliver=None, authorize_order=None):
        """Inject the database, trusted manifest, payment adapter and private reader."""

        self.db = store
        self.courses = {c["id"]: c for c in config["courses"]}
        self.exams = config["exams"]
        self.open_exams = config["open_exams"]
        self.merchant = merchant
        self.read = read
        self.origin = origin
        self.secure = origin.startswith("https://")
        self.recovery = recovery
        self.deliver = deliver
        self.authorize_order = authorize_order
        self.certificates = None

    def Handle(self, method, path, headers, raw=b"", deliver=None):
        """Accept form posts only for notifications, never for a browser session."""

        try:
            if len(raw) > MAX_BODY:
                raise Refused

            if method == "POST" and path == "/api/result":
                if self.merchant is None:
                    raise Refused

                fields = parse_qs(raw.decode(), keep_blank_values=True, max_num_fields=40)

                if any(len(v) != 1 for v in fields.values()):
                    raise Refused

                form = {k: v[0] for k, v in fields.items()}
                ack = self.db.Run(lambda tx: self.merchant.Confirm(tx, form))

                return Reply(ack.encode(), "text/plain")

            route = re.fullmatch(r"/api/([a-z0-9-]+)/([a-z]+)(?:/([a-z0-9-]+\.[a-z]+))?", path)

            if not route or route[1] not in self.courses:
                return Reply(b"{}", status=404)

            slug, action, file = route.groups()
            name = ("__Host-" if self.secure else "") + "academy-" + slug
            cookie = SimpleCookie(headers.get("cookie", ""))
            sid = Digest(cookie[name].value if name in cookie else "")
            payload = {}

            if method == "POST":
                if (headers.get("origin") != self.origin or file
                        or headers.get("content-type", "").split(";")[0] != "application/json"):
                    raise Refused

                payload = json.loads(raw)

                if not isinstance(payload, dict):
                    raise Refused

            elif method != "GET" or action != "files" or not file:
                raise Refused

            step = payload.get("step")
            prompts = self.open_exams.get(slug, {})

            if action == "exam" and isinstance(step, str) and step in prompts:
                return self.Assess(slug, step, prompts[step], payload.get("answers"))

            if self.courses[slug]["access"] == "free":
                if action == "status":
                    return Json(status="free")

                raise Refused

            if self.merchant is None:
                if action == "status":
                    return Json(status="disabled")

                raise Refused

            if self.courses[slug]["access"] == "demo" and action in ("mail", "verify", "unlink", "save", "load"):
                raise Refused

            if action == "mail" and not (deliver or self.deliver):
                raise Refused

            if action == "order" and self.authorize_order:
                self.authorize_order(slug, self.courses[slug], headers)

            reply = self.db.Run(lambda tx: self.Act(tx, slug, name, sid, action, payload))

            if action == "mail":
                # External delivery must never be repeated by a YDB transaction retry.
                if reply:
                    (deliver or self.deliver)(reply)

                return Json(accepted=True)

            if action == "files":
                return self.Material(slug, file)

            if action == "exam":
                step = payload["step"]
                exam = json.loads(self.Material(slug, step + ".json").body)

                result = self.Assess(slug, step, exam, payload.get("answers"))

                if self.certificates and slug == "zero" and step == "watch" and json.loads(result.body)["passed"]:
                    self.certificates.Pass(reply)

                return result

            if action == "certificate" and self.certificates and slug == "zero":
                return self.certificates.Download(reply, payload)

            return reply

        except (Refused, ValueError, UnicodeError, RecursionError):
            return Reply(b"{}", status=403)

    def Assess(self, slug, step, exam, answers):
        """Record attempt totals without any answers, identifiers or learner code."""

        def Record(passed, missed):
            """Keep the counter increment inside one database transaction."""

            self.db.Run(lambda tx: RecordExam(tx, slug, step, passed, missed))

        return Grade(self.exams[slug][step], exam, answers, Record)

    def Material(self, slug, file):
        """Allow only exact published lesson artifacts of the entitled course."""

        for step in self.courses[slug]["steps"]:
            if step.get("module") in self.courses[slug].get("open_modules", []):

                continue

            lesson_files = (".json", ".svg") if step.get("has_chart", True) else (".json",)
            suffixes = {"lab": lesson_files + ("-en.html", "-ru.html", "-en.ipynb", "-ru.ipynb"),
                        "exam": (".json",), "lesson": () if "text" in step else lesson_files}.get(step["kind"], ())

            if any(file == step["id"] + suffix for suffix in suffixes):
                mime = TYPES[file.split(".")[-1]]

                return Reply(self.read(slug + "/" + file), mime)

        raise Refused

    def Act(self, tx, slug, name, sid, action, payload):
        """Resolve rights on every request, including requests from existing sessions."""

        if action == "status":
            Maintain(tx)

        link = tx.Get("s:" + sid)
        order = None

        if action == "recover":
            token = payload.get("key")

            if not isinstance(token, str) or not re.fullmatch("[a-zA-Z0-9_-]{43}", token):
                raise Refused

            digest = Digest(token)
            invoice = tx.Get("r:" + digest)
            order = tx.Get("o:" + invoice) if invoice else None

            if not order or order.get("hash") != digest or order["status"] != "paid":
                raise Refused

        elif isinstance(link, dict) and type(link.get("expires")) is int and link["expires"] > time.time():
            order = tx.Get("o:" + link["order"])

        if order and (order["course"] != slug or order["mode"] != self.merchant.Mode()):
            raise Refused

        state = order["status"] if order else "locked"

        # Do not offer a stale demo invoice after a price change. Keep existing paid rights.
        if (order and state == "pending" and self.courses[slug]["access"] == "demo"
                and order["amount"] != self.courses[slug]["price"]):
            state = "locked"

        recovery = self.recovery if self.courses[slug]["access"] == "paid" else None

        if action in ("mail", "verify") and recovery:
            result = recovery.Challenge(tx, slug, self.merchant.Mode(), order, payload, action == "verify")

            if action == "mail":
                return result

            if result is None:
                # A normal denial commits the failed attempt or expired-code deletion.
                return Reply(b"{}", status=403)

            if payload["purpose"] == "bind":
                return Json(linked=True)

            return Session(tx, name, result, Json(status="paid"), self.secure)

        if action == "recover" and order:
            if not AllowGrant(tx, order["id"]):
                raise Refused

            return Session(tx, name, order["id"], Json(status="paid"), self.secure)

        if action == "order":
            if order and not self.merchant.local and order.get("status") not in ("pending", "paid"):
                raise Refused

            if self.authorize_order:
                # A shared write key serializes different clients and function instances.
                # A restored order also consumes the allowance, even without the marker.
                if tx.Get("stage:ordered") is not None or tx.Orders():
                    raise Refused

                tx.Put("stage:ordered", True)

            if state == "pending":
                return Json(status=state, checkout=self.merchant.Checkout(order))

            if state == "paid":
                return Json(status=state)

            invoice = str(secrets.randbelow(900_000_000) + 100_000_000)

            if tx.Get("o:" + invoice):
                raise Refused

            order = dict(id=invoice, course=slug, status="pending", mode=self.merchant.Mode(),
                         amount=self.courses[slug]["price"])
            tx.Put("o:" + invoice, order)
            reply = Json(status="pending", checkout=self.merchant.Checkout(order))

            return Session(tx, name, invoice, reply, self.secure)

        if action == "simulate" and self.merchant.local and order and state == "pending":
            if payload.get("success") is True:
                self.merchant.Confirm(tx, self.merchant.Simulate(order))

            else:
                order["status"] = "failed"
                tx.Put("o:" + order["id"], order)

            return Json(accepted=True)

        if action == "status" and (not order or state != "paid" or "hash" in order):
            return Json(status=state, simulator=self.merchant.local, email=bool(recovery),
                        preview=bool(recovery and recovery.preview),
                        linked=bool(recovery and order and order.get("email_tag")))

        if not order or state != "paid":
            raise Refused

        final = action == "exam" and payload.get("step") == "watch" and "watch" in self.exams[slug]

        if self.certificates and slug == "zero" and (action == "certificate" or final):
            # This private binding never crosses the HTTP boundary.
            return Digest("demo-certificate:" + order["id"])

        if action in ("save", "load"):
            return Progress(tx, order["id"], action, payload)

        if action == "unlink" and order.get("email_tag"):
            order.pop("email_consent", None)
            tx.Put("e:" + order.pop("email_tag"), None)
            tx.Put("restore:" + order["id"], None)
            tx.Put("o:" + order["id"], order)

            return Json(linked=False)

        if action in ("status", "rotate"):
            if old_digest := order.get("hash"):
                tx.Put("r:" + old_digest, None)
                ClearPending(tx, order["id"])

            token = secrets.token_urlsafe(32)
            order["hash"] = Digest(token)
            tx.Put("r:" + order["hash"], order["id"])
            tx.Put("o:" + order["id"], order)

            return Json(status="paid", key=token, email=bool(recovery),
                        preview=bool(recovery and recovery.preview), linked=bool(recovery and order.get("email_tag")))

        if action == "files" or (action == "exam" and isinstance(payload.get("step"), str)
                                 and payload["step"] in self.exams[slug]):
            return Json()

        raise Refused
