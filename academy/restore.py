"""Rebuild one offline Academy pilot from verified bytes and an independent current ledger."""

import argparse
import base64
import json
import ntpath
import re
import sqlite3
import tempfile
import time
from contextlib import closing
from pathlib import Path

from .backup import LIMIT, Digest, Encode, OpenVerified
from .store import LocalTx

MAX_AGE = 300
IDENTITY = ("id", "course", "amount", "mode")
ORDER_FIELDS = {*IDENTITY, "status", "hash", "email_tag", "email_consent"}


def Unique(pairs: list[tuple]) -> dict:
    """Reject ambiguous JSON keys at every level of the independent ledger."""

    record = dict(pairs)

    if len(record) != len(pairs):
        raise ValueError("Duplicate ledger field")

    return record


def CheckFresh(ledger: dict, operation: int) -> None:
    """Pin the last independently confirmed operation as well as the observation time."""

    if (type(operation) is not int or operation < 0 or type(ledger["operation"]) is not int
            or ledger["operation"] != operation or type(ledger["as_of"]) is not int
            or not 0 <= time.time() - ledger["as_of"] <= MAX_AGE):
        raise ValueError("Missing or stale ledger checkpoint")


def Orders(items: list[dict], owners: dict) -> dict[str, dict]:
    """Validate pilot identities and disallow reassigning a digest across either history."""

    if not isinstance(items, list) or len(items) > 500:
        raise ValueError("Invalid pilot order count")

    result = {}

    for order in items:
        invoice = order["id"]

        if (not re.fullmatch("[0-9]{9}", invoice) or invoice in result or set(order) - ORDER_FIELDS
                or order["mode"] not in ("local", "robokassa-test")
                or (order["course"], order["amount"]) != ("zero", "10.00")
                or order["status"] not in ("paid", "revoked", "pending", "failed")):
            raise ValueError("Invalid pilot order")

        if (order["status"] != "paid" and {"hash", "email_tag"} & order.keys()
                or ("email_tag" in order) != ("email_consent" in order)):
            raise ValueError("Invalid recovery state")

        if "email_tag" in order:
            consent = order["email_consent"]

            if ("hash" not in order or set(consent) != {"version", "confirmed"}
                    or not re.fullmatch("[0-9]{4}-[0-9]{2}-[0-9]{2}", consent["version"])
                    or type(consent["confirmed"]) is not int or consent["confirmed"] <= 0):
                raise ValueError("Invalid verified email binding")

        for field in ("hash", "email_tag"):
            if field in order:
                digest = order[field]

                if (not re.fullmatch("[0-9a-f]{64}", digest)
                        or owners.setdefault((field, digest), invoice) != invoice):
                    raise ValueError("Invalid or reassigned recovery index")

        result[invoice] = order

    return result


def Reconcile(snapshot: dict, ledger: dict) -> dict:
    """Build the complete write set without copying a session or obsolete recovery index."""

    owners: dict = {}
    old = Orders(snapshot["orders"], owners)
    current = Orders(ledger["orders"], owners)
    packets = snapshot["progress"]
    rotations = {}
    selected = {}
    rows: dict = {}

    if (current.keys() != old.keys() or not packets.keys() <= old.keys()
            or (old and ledger["operation"] < len(old))
            or (len(old) > 1 and any(order["mode"] == "robokassa-test" for order in old.values()))):
        raise ValueError("Resolve order coverage first")

    for invoice, source in old.items():
        event = current[invoice]
        status = event["status"]

        if (any(event[key] != source[key] for key in IDENTITY)
                or status != source["status"] and status != "revoked"):
            raise ValueError("Conflicting payment history")

        rows["o:" + invoice] = event

        if event["mode"] == "robokassa-test":
            rows["stage:ordered"] = True

        if status != "paid":

            continue

        if not event.get("hash"):
            raise ValueError("Missing current recovery index")

        if source.get("hash") != event["hash"]:
            rotations[invoice] = {"before": source.get("hash"), "after": event["hash"]}

        rows["r:" + event["hash"]] = invoice

        if "email_tag" in event:
            rows["e:" + event["email_tag"]] = invoice

        if invoice in packets:
            packet = packets[invoice]
            body = base64.b64decode(packet["packet"], validate=True)

            if (set(packet) != {"packet", "revision"} or type(packet["revision"]) is not int
                    or packet["revision"] < 1 or not 46 <= len(body) <= 11500 or body[0] != 1):
                raise ValueError("Invalid progress packet")

            selected[invoice] = Digest(Encode(packet))
            rows["progress:" + invoice] = packet

    if rotations != ledger["rotations"] or selected != ledger["progress"]:
        raise ValueError("Unconfirmed key change or progress binding")

    return rows


def Records(db: sqlite3.Connection) -> dict:
    """Read every table row including any unrelated sessions or counters."""

    return {key: json.loads(value) for key, value in db.execute("SELECT k,v FROM records")}


def Populate(db: sqlite3.Connection, snapshot: dict, ledger: dict, operation: int) -> None:
    """Preflight identity, freshness, schema and emptiness inside the only write transaction."""

    with db:
        db.execute("BEGIN IMMEDIATE")
        columns = [row[1:] for row in db.execute("PRAGMA table_info(records)")]

        if columns != [("k", "TEXT", 0, None, 1), ("v", "TEXT", 1, None, 0)]:
            raise ValueError("Unexpected target schema")

        if db.execute("SELECT 1 FROM records LIMIT 1").fetchone():
            raise ValueError("Occupied target")

        rows = Reconcile(snapshot, ledger)
        CheckFresh(ledger, operation)
        tx = LocalTx(db)

        for key, value in rows.items():
            tx.Put(key, value)

        if Records(db) != rows:
            raise ValueError("Database reconstruction failed")


def Release(files: dict[str, bytes]) -> dict[str, bytes]:
    """Limit restoration to release data and reject platform-dependent path collisions."""

    payload = {name: data for name, data in files.items() if name != "data.json"}
    seen: set[str] = set()

    for name in payload:
        if (name not in ("schema.json", "RECOVERY.md") and not name.startswith(("objects/", "source/"))
                or ntpath.isreserved(name) or name.casefold() in seen):
            raise ValueError("Unsupported release member")

        seen.add(name.casefold())

    for name in seen:
        if any(parent.as_posix() in seen for parent in Path(name).parents):
            raise ValueError("Conflicting member paths")

    courses = json.loads(payload["objects/server.json"])["courses"]
    pilot = [course for course in courses if course["id"] == "zero"]

    if (len(pilot) != 1 or pilot[0]["access"] != "demo" or pilot[0]["price"] != "10.00"
            or "source/courses/zero/course.json" not in payload):
        raise ValueError("Missing pilot release")

    for step in pilot[0]["steps"]:
        if step["kind"] == "lab" and f"source/courses/zero/{step['id']}.ipynb" not in payload:
            raise ValueError("Missing instructor notebook")

    return payload


def Empty(target: Path) -> None:
    """Require a dedicated, existing, empty local directory."""

    if target.is_symlink() or target.is_junction() or not target.is_dir() or any(target.iterdir()):
        raise ValueError("Expected an empty recovery directory")


def Restore(data: bytes, digest: str, revision: str, identity: str, current: bytes,
            checkpoint: str, operation: int, target: Path) -> dict:
    """Rebuild privately, verify bytes and publish one offline directory without serving it."""

    start = time.monotonic()
    target = target.absolute()
    Empty(target)

    if Digest(current) != checkpoint:
        raise ValueError("Unexpected ledger digest")

    ledger = json.loads(current, object_pairs_hook=Unique)

    if (set(ledger) != {"schema", "archive", "operation", "as_of", "orders", "rotations", "progress"}
            or ledger["archive"] != digest or type(ledger["schema"]) is not int or ledger["schema"] != 1):
        raise ValueError("Incompatible checkpoint")

    CheckFresh(ledger, operation)
    _, files = OpenVerified(data, digest, revision, identity)
    payload = Release(files)
    snapshot = json.loads(files["data.json"], object_pairs_hook=Unique)

    if set(snapshot) != {"schema", "orders", "progress"} or type(snapshot["schema"]) is not int:
        raise ValueError("Incompatible snapshot")

    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("CREATE TABLE records (k TEXT PRIMARY KEY, v TEXT NOT NULL)")
        Populate(db, snapshot, ledger, operation)
        payload["pilot.db"] = db.serialize()

    with tempfile.TemporaryDirectory(dir=target) as temp:
        stage = Path(temp) / "pilot"

        for name, content in payload.items():
            path = stage / name
            path.parent.mkdir(parents=True, exist_ok=True)

            with path.open("xb") as output:
                output.write(content)

            if Digest(path.read_bytes()) != Digest(content):
                raise ValueError("Incomplete restored file")

        with closing(sqlite3.connect((stage / "pilot.db").as_uri() + "?mode=ro", uri=True)) as check:
            if check.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                raise ValueError("Integrity check failed")

        if list(target.iterdir()) != [Path(temp)]:
            raise ValueError("Concurrent destination change")

        CheckFresh(ledger, operation)
        stage.rename(target / "pilot")

    return dict(last_operation=operation, orders=len(snapshot["orders"]), seconds=round(time.monotonic() - start, 3))


def Main() -> None:
    """Load protected inputs from files and report only aggregate offline results."""

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("target", type=Path)
    parser.add_argument("--identity", type=Path, required=True)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--ledger", type=Path, required=True)
    parser.add_argument("--ledger-sha256", required=True)
    parser.add_argument("--last-operation", type=int, required=True)
    args = parser.parse_args()
    identity, = [line.strip() for line in args.identity.read_text(encoding="utf-8").splitlines()
                 if line.strip() and not line.startswith("#")]

    with args.archive.open("rb") as source:
        data = source.read(LIMIT + 65537)

    print(json.dumps(Restore(data, args.sha256, args.revision, identity, args.ledger.read_bytes(),
                             args.ledger_sha256, args.last_operation, args.target)))


if __name__ == "__main__":
    try:
        Main()

    except Exception:
        raise SystemExit("Recovery failed. Keep the target offline.") from None
