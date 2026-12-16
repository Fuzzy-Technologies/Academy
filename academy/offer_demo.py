"""Rehearse transferable, single-use offers without touching checkout or course grants."""

import hashlib
import re
import secrets
from dataclasses import dataclass

from .identity import CheckId
from .store import LocalTx


@dataclass(frozen=True)
class Campaign:
    """Define one version of a synthetic course pair, with a total issuance limit."""

    name: str
    source: str
    target: str
    limit: int
    expires: int | None = None

    def __post_init__(self):
        """Validate policy values before accepting any event."""

        CheckId(self.name)

        if (CheckId(self.source) == CheckId(self.target) or type(self.limit) is not int or self.limit < 1
                or self.expires is not None and (type(self.expires) is not int or self.expires < 1)):
            raise ValueError("Invalid campaign")

    def Terms(self) -> dict:
        """Return the immutable terms attached to an issuance."""

        return dict(source=self.source, target=self.target, limit=self.limit, expires=self.expires)


def Fingerprint(code: str) -> str:
    """Use a digest for storage and never include the transferable value in audit entries."""

    if not isinstance(code, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{32}", code):
        raise ValueError("Invalid offer format")

    return hashlib.sha256(code.encode("ascii")).hexdigest()


def Eligible(tx: LocalTx, person: int, course: str) -> bool:
    """Require independent synthetic facts about the same learner and source course."""

    prefix = f"practice:{course}:{person}:"

    return tx.Get(prefix + "purchase") == "paid" and tx.Get(prefix + "completion") is True


def CheckTime(now: int) -> None:
    """Require a trusted nonnegative whole second in this simulation."""

    if type(now) is not int or now < 0:
        raise ValueError("Invalid event time")


def Issue(tx: LocalTx, policy: Campaign, person: int, now: int) -> str | None:
    """Issue once in the calling transaction, including on concurrent completion replay."""

    CheckTime(now)

    if type(person) is not int or person < 1:
        raise ValueError("Invalid synthetic learner")

    if (policy.expires is not None and now >= policy.expires) or not Eligible(tx, person, policy.source):
        return None

    key = "offer-campaign:" + policy.name
    terms = policy.Terms()
    batch = tx.Get(key) or dict(terms=terms, issued=0)

    if batch["terms"] != terms:
        raise ValueError("Changed terms require a new campaign")

    marker = f"offer-issued:{policy.name}:{person}"

    if tx.Get(marker) is not None or batch["issued"] >= policy.limit:
        return None

    code = secrets.token_urlsafe(24)
    fingerprint = Fingerprint(code)
    record = "offer:" + fingerprint

    if tx.Get(record) is not None:
        raise ValueError("Offer collision")

    batch["issued"] += 1
    tx.Put(key, batch)
    tx.Put(marker, fingerprint)
    tx.Put(record, dict(campaign=policy.name, person=person, terms=terms, issued=now, state="issued"))
    return code


def Finish(tx: LocalTx, code: str, now: int, *, redeem_for: str | None) -> bool:
    """Require an explicit target for redemption or an explicit revocation decision."""

    CheckTime(now)
    key = "offer:" + Fingerprint(code)
    record = tx.Get(key)

    if not record or record["state"] != "issued" or now < record["issued"]:
        return False

    terms = record["terms"]

    if redeem_for is not None:
        if (redeem_for != terms["target"] or terms["expires"] is not None and now >= terms["expires"]
                or not Eligible(tx, record["person"], terms["source"])):
            return False

    record.update(state="revoked" if redeem_for is None else "redeemed", finished=now)
    tx.Put(key, record)
    return True


def Revoke(tx: LocalTx, code: str, now: int) -> bool:
    """Withdraw a previously issued code without recycling its slot."""

    return Finish(tx, code, now, redeem_for=None)


def RevokeIssued(tx: LocalTx, policy: Campaign, person: int, now: int) -> bool:
    """Revoke by the original issuance after cancellation, without asking for the transferred code."""

    CheckTime(now)

    if type(person) is not int or person < 1:
        raise ValueError("Invalid synthetic learner")

    digest = tx.Get(f"offer-issued:{policy.name}:{person}")

    if digest is None:
        return False

    if not isinstance(digest, str) or not re.fullmatch("[0-9a-f]{64}", digest):
        raise ValueError("Inconsistent issuance marker")

    key = "offer:" + digest
    record = tx.Get(key)

    if (not record or record["campaign"] != policy.name or record["person"] != person
            or record["terms"] != policy.Terms()):
        raise ValueError("Inconsistent offer assignment")

    if record["state"] != "issued" or now < record["issued"]:
        return False

    tx.Put(key, dict(record, state="revoked", finished=now))
    return True
