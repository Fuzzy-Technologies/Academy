"""Optional course recovery. Deliver codes only after committing the challenge."""

import hashlib
import hmac
import re
import secrets
import time
from dataclasses import dataclass, field

from .payments import Digest, Refused

CONSENT = "2026-12-14"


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
            if challenge.get("sent", 0) + 60 > now or (tx.Get("cool:" + tag) or 0) + 60 > now:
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

        code = payload.get("code")

        if (not isinstance(code, str) or not re.fullmatch("[a-f0-9]{24}", code)
                or challenge.get("sent", 0) + 600 <= now or tag != challenge.get("tag")
                or challenge.get("epoch") != order.get("hash")
                or not hmac.compare_digest(challenge.get("digest", ""), Digest(code))):
            raise Refused

        tx.Put(key, {})

        if bind:
            tx.Put(index, order["id"])
            order["email_tag"] = tag
            order["email_consent"] = dict(version=CONSENT, confirmed=now)
            tx.Put("o:" + order["id"], order)
            # Allow the owner to test recovery immediately after verification.
            tx.Put("cool:" + tag, 0)

        return order["id"]
