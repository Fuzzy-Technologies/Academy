"""Portable order export, offline reconciliation and revocation for the pilot."""

import argparse
import json
import os
import re
import sys
from pathlib import Path

from .cloud import Ydb
from .payments import ORDER_STATES
from .recovery import Cleanup, ClearPending
from .store import LOCAL, SQLite

TEST_PHASES = ("empty", "pending", "confirmed", "recoverable", "failed", "revoked")


def Revoke(tx, invoice):
    """Make revocation terminal even if ResultURL is delivered again."""

    order = tx.Get("o:" + invoice)

    if not order or order["status"] not in ("paid", "revoked"):
        raise ValueError("A confirmed order is required")

    ClearPending(tx, invoice)
    tx.Put("grant:" + invoice, None)
    order["status"] = "revoked"
    if digest := order.pop("hash", None):
        tx.Put("r:" + digest, None)

    if order.get("email_tag"):
        order.pop("email_consent", None)
        tx.Put("e:" + order.pop("email_tag"), None)

    tx.Put("o:" + invoice, order)


def Export(store):
    """Export a consistent snapshot with hashes, never browser sessions."""

    return {"schema": 1, "orders": store.Run(lambda tx: tx.Orders())}


def Counts(store):
    """Return only aggregate state counts from a single consistent read."""

    totals = dict.fromkeys(ORDER_STATES, 0)
    seen = set()

    for order in store.Run(lambda tx: tx.Orders()):
        state = order.get("status")
        invoice = order.get("id")

        if state not in ORDER_STATES or not invoice or invoice in seen:
            raise ValueError("Reconcile inconsistent order ledger")

        seen.add(invoice)
        totals[state] += 1

    return totals


def TestPhase(tx, invoice=None):
    """Read the isolated Test slot, order and recovery index in a single transaction."""

    orders = tx.Page("o:", "o;", 2)
    keys = tx.Page("r:", "r;", 2)
    slot = tx.Page("stage:", "stage;", 2)

    if any(tx.Get(key) is not None for key in ("o:", "r:", "stage:")):
        raise ValueError("Incomplete Test record")

    if not orders and not keys and not slot and invoice is None:
        return "empty"

    if (len(slot) != 1 or slot[0][0] != "stage:ordered" or slot[0][1] is not True
            or len(orders) != 1):
        raise ValueError("Expected one reserved Test order")

    name, order = orders[0]

    if (not isinstance(order, dict) or not re.fullmatch(r"o:[1-9][0-9]{8}", name)
            or order.get("id") != name[2:] or (invoice is not None and invoice != name[2:])
            or order.get("mode") != "robokassa-test" or order.get("course") != "zero"
            or order.get("amount") != "10.00" or order.get("status") not in ORDER_STATES):
        raise ValueError("Unexpected Test order")

    state = order["status"]

    if "hash" not in order and not keys:
        return "confirmed" if state == "paid" else state

    digest = order.get("hash")

    if (state != "paid" or not isinstance(digest, str) or not re.fullmatch("[0-9a-f]{64}", digest)
            or keys != [("r:" + digest, order["id"])]):
        raise ValueError("Inconsistent Test recovery index")

    return "recoverable"


def Restore(tx, snapshot, ledger):
    """Require a full independently reconciled payment ledger before cutover."""

    if tx.Orders() or snapshot["schema"] != 1:
        raise ValueError("Expected empty destination and schema 1")

    orders = snapshot["orders"]

    if len(ledger) != len(orders) or set(ledger) != {o["id"] for o in orders}:
        raise ValueError("Resolve missing, duplicate or newer orders offline")

    for source in orders:
        order = source.copy()
        invoice = order["id"]
        event = ledger[invoice]
        status = event["status"]

        if (not re.fullmatch("[0-9]{9}", invoice)
                or status not in ORDER_STATES
                or any(order[k] != event[k] for k in ("amount", "course", "mode"))
                or (status != "revoked" and any(order.get(k) != event.get(k) for k in ("hash", "email_tag")))):
            raise ValueError("Reconcile identity, amount and latest key rotation first")

        if order["status"] == "revoked" or status == "revoked":
            order["status"] = "revoked"
            order.pop("hash", None)
            order.pop("email_tag", None)
            order.pop("email_consent", None)

        elif status != order["status"]:
            raise ValueError("Resolve status discrepancy offline")

        if order["status"] == "paid" and "hash" in order:
            tx.Put("r:" + order["hash"], invoice)

            if tag := order.get("email_tag"):
                if not re.fullmatch("[0-9a-f]{64}", tag) or tx.Get("e:" + tag):
                    raise ValueError("Invalid or duplicate recovery binding")

                tx.Put("e:" + tag, invoice)

        tx.Put("o:" + invoice, order)


def Main():
    """Use a protected pipe for snapshots and explicit file inputs for restore."""

    parser = argparse.ArgumentParser()
    parser.add_argument("--db", type=Path, default=LOCAL)
    parser.add_argument("--ydb", action="store_true")
    actions = parser.add_subparsers(dest="action", required=True)
    actions.add_parser("counts")
    check = actions.add_parser("check-test-order")
    check.add_argument("expected", choices=TEST_PHASES)
    check.add_argument("--match-invoice", action="store_true", help="Read one expected invoice from stdin")
    actions.add_parser("export")
    actions.add_parser("cleanup")
    actions.add_parser("revoke").add_argument("invoice")
    restore = actions.add_parser("restore")
    restore.add_argument("snapshot", type=Path)
    restore.add_argument("ledger", type=Path)
    args = parser.parse_args()

    db: SQLite | Ydb

    if args.ydb:
        db = Ydb(os.environ["ACADEMY_YDB"])

    else:
        if args.action == "restore" and args.db.exists():
            raise ValueError("Use a new database path")

        if args.action != "restore" and not args.db.exists():
            raise ValueError("Missing pilot database")

        db = SQLite(args.db, read_only=args.action in ("counts", "check-test-order"))

    if args.action == "counts":
        json.dump(Counts(db), sys.stdout)

    elif args.action == "check-test-order":
        invoice = sys.stdin.readline(12).rstrip("\r\n") if args.match_invoice else None

        try:
            phase = db.Run(lambda tx: TestPhase(tx, invoice))

        except ValueError:
            raise SystemExit("Test evidence is inconsistent") from None

        if phase != args.expected:
            raise SystemExit("Test phase differs from expectation")

        json.dump({"phase": phase, "invoice_matched": invoice is not None}, sys.stdout)

    elif args.action == "export":
        json.dump(Export(db), sys.stdout)

    elif args.action == "cleanup":
        cursor = db.Run(Cleanup)

        while cursor:
            cursor = db.Run(lambda tx: Cleanup(tx, cursor))

    elif args.action == "restore":
        snapshot = json.loads(args.snapshot.read_text(encoding="utf-8"))
        ledger = json.loads(args.ledger.read_text(encoding="utf-8"))
        db.Run(lambda tx: Restore(tx, snapshot, ledger))

    else:
        db.Run(lambda tx: Revoke(tx, args.invoice))


if __name__ == "__main__":
    Main()
