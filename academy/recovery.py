"""Optional course recovery. Deliver codes only after committing the challenge."""

import hashlib
import hmac
import re
import secrets
import time
from dataclasses import dataclass, field

from .payments import Digest, Refused

CONSENT = "2026-12-14"
CODE_TTL = 600
COOLDOWN = 60
MAX_ERRORS = 5
KEY_GRANTS = 5
TEMPORARY = ("s:", "bind:", "restore:", "cool:", "grant:")
PAGE_SIZE = 32


def AllowGrant(tx, invoice):
    """Bound new sessions per verified key. Unknown keys never consume another order's budget."""

    key = "grant:" + invoice
    now = int(time.time())
    quota = tx.Get(key)

    if quota is not None and (not isinstance(quota, dict) or type(quota.get("expires")) is not int
                              or type(quota.get("count")) is not int or quota["count"] < 0):
        raise Refused

    if quota is None or quota["expires"] <= now:
        quota = dict(expires=now + COOLDOWN, count=0)

    if quota["count"] >= KEY_GRANTS:
        return False

    quota["count"] += 1
    tx.Put(key, quota)

    return True


def ClearPending(tx, invoice):
    """Forget temporary codes and limits when the underlying key disappears."""

    for prefix in ("bind:", "restore:", "grant:"):
        tx.Put(prefix + invoice, None)


def Expired(prefix, value, now):
    """Only purge recognized temporary records, including legacy consumed codes."""

    if prefix == "cool:":
        return type(value) is int and value + COOLDOWN <= now

    if not isinstance(value, dict):
        return False

    if prefix in ("bind:", "restore:"):
        return not value or (type(value.get("sent")) is int and value["sent"] + CODE_TTL <= now)

    return prefix in ("s:", "grant:") and type(value.get("expires")) is int and value["expires"] <= now


def Cleanup(tx, cursor=TEMPORARY[0]):
    """Reclaim one page in one transaction. Each prefix range ends just after the colon."""

    if not isinstance(cursor, str) or not cursor.startswith(TEMPORARY):
        raise ValueError("Invalid cleanup range")

    prefix = cursor.partition(":")[0] + ":"
    index = TEMPORARY.index(prefix)
    end = prefix[:-1] + ";"
    rows = tx.Page(cursor, end, PAGE_SIZE)
    now = int(time.time())

    for key, value in rows:
        if not cursor < key < end:
            raise ValueError("Unexpected cleanup cursor")

        if Expired(prefix, value, now):
            tx.Put(key, None)

        cursor = key

    if len(rows) == PAGE_SIZE:
        return cursor

    return TEMPORARY[index + 1] if index + 1 < len(TEMPORARY) else None


def Maintain(tx):
    """Advance the sweep on status reads, at most one page per request."""

    now = int(time.time())
    state = tx.Get("cleanup") or {}

    if state.get("next", 0) <= now:
        cursor = Cleanup(tx, state.get("cursor", TEMPORARY[0]))
        tx.Put("cleanup", dict(cursor=cursor) if cursor else dict(next=now + COOLDOWN))


@dataclass(repr=False)
class Message:
    """Transient delivery data, never serialized into the store or HTTP reply."""

    address: str
    code: str
    lang: str
    bind: bool


@dataclass(frozen=True)
class Recovery:
    """Use a separate, persistent HMAC key. Never reuse a payment password."""

    secret: bytes = field(repr=False)
    preview: bool = False

    def __post_init__(self):
        """Reject undersized digest keys before processing any address."""

        if len(self.secret) < 32:
            raise ValueError("A separate random recovery secret is required")

    def Identity(self, payload, mode, slug):
        """Keep the local part exact, normalizing only the ASCII domain."""

        email = payload.get("email")

        if not isinstance(email, str) or len(email) > 254 or not re.fullmatch(
                r"[a-zA-Z0-9_+.%\-]{1,64}@[a-zA-Z0-9-]+(?:\.[a-zA-Z0-9-]+)+", email):
            raise Refused

        local, domain = email.split("@")
        address = local + "@" + domain.lower()

        if self.preview and domain.lower() != "example.test":
            raise Refused

        value = f"{mode}:{slug}:{address}".encode()

        return address, hmac.new(self.secret, value, hashlib.sha256).hexdigest()

    def Challenge(self, tx, slug, mode, order, payload, verify):
        """Require a paid session to bind. Restore only a previously verified address."""

        bind = payload.get("purpose") == "bind"

        if payload.get("purpose") not in ("bind", "restore"):
            raise Refused

        if bind and payload.get("consent") != CONSENT:
            raise Refused

        address, tag = self.Identity(payload, mode, slug)
        index = "e:" + tag
        invoice = tx.Get(index)
        existing = tx.Get("o:" + invoice) if invoice else None
        linked = (existing and existing["status"] == "paid" and existing.get("email_tag") == tag
                  and existing["course"] == slug and existing["mode"] == mode)

        if bind:
            if not order or order["status"] != "paid" or not order.get("hash") or order.get("email_tag"):
                raise Refused

            if linked:
                if verify:
                    raise Refused

                return None

        elif not linked:
            if verify:
                raise Refused

            return None

        else:
            order = existing

        key = ("bind:" if bind else "restore:") + order["id"]
        challenge = tx.Get(key) or {}
        now = int(time.time())

        if not verify:
            last = tx.Get("cool:" + tag)

            if ((challenge and challenge["sent"] + COOLDOWN > now)
                    or (last is not None and last + COOLDOWN > now)):
                return None

            # Bound the small test stage's total mail spend even across different orders.
            window = now // 3600
            quota = tx.Get("mail:quota") or {}
            count = quota.get("count", 0) if quota.get("window") == window else 0

            if count >= 30:
                return None

            code = secrets.token_hex(12)
            tx.Put(key, dict(sent=now, digest=Digest(code), tag=tag, epoch=order["hash"]))
            tx.Put("cool:" + tag, now)
            tx.Put("mail:quota", dict(window=window, count=count + 1))

            return Message(address, code, payload.get("lang", "en"), bind)

        if not challenge or tag != challenge.get("tag"):
            return None

        if challenge["sent"] + CODE_TTL <= now or challenge.get("epoch") != order.get("hash"):
            tx.Put(key, None)

            return None

        code = payload.get("code")

        if (not isinstance(code, str) or not re.fullmatch("[a-f0-9]{24}", code)
                or not hmac.compare_digest(challenge["digest"], Digest(code))):
            challenge["errors"] = challenge.get("errors", 0) + 1
            # Keep the resend delay even after invalidating the code.
            tx.Put(key, challenge if challenge["errors"] < MAX_ERRORS else dict(sent=challenge["sent"]))

            return None

        tx.Put(key, None)

        if bind:
            tx.Put(index, order["id"])
            order["email_tag"] = tag
            order["email_consent"] = dict(version=CONSENT, confirmed=now)
            tx.Put("o:" + order["id"], order)
            # Allow the owner to test recovery immediately after verification.
            tx.Put("cool:" + tag, None)

        return order["id"]
