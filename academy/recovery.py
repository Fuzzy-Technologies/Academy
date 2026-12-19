"""Limit key-based access recovery and expire transient records from current and previous versions."""

import time

from .payments import Refused

CODE_TTL = 600
COOLDOWN = 60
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
    """Invalidate both challenges without resetting the purchase's recovery window."""

    for prefix in ("bind:", "restore:"):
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
