"""Create and independently verify a bounded, age-encrypted Academy pilot backup."""

import argparse
import base64
import hashlib
import io
import json
import os
import re
import sqlite3
import subprocess
import tempfile
from contextlib import closing
from pathlib import Path
from zipfile import ZIP_STORED, ZipFile

import pyrage

from .build import DIST, ROOT
from .cloud import Ydb
from .release_check import CheckRelease, Decode
from .store import LocalTx

LIMIT = 64 * 1024 * 1024
SCHEMA = {"schema": 1, "table": "records", "primary_key": "k", "columns": {"k": "Utf8", "v": "Utf8"}}


def Encode(value) -> bytes:
    """Give portable JSON members a canonical byte representation."""

    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def Digest(data: bytes) -> str:
    """Use content hashes as portable object version identifiers."""

    return hashlib.sha256(data).hexdigest()


def Versions(files: dict[str, bytes]) -> dict[str, str]:
    """Cover every member, including restricted materials and the recovery guide."""

    return {path: Digest(data) for path, data in files.items()}


def Revision(revision: str) -> None:
    """Require the full commit ID of an independently selected checkout."""

    if not re.fullmatch("[0-9a-f]{40}", revision):
        raise ValueError("Expected a complete Git commit ID")


def Assets(revision: str, dist: Path) -> dict[str, bytes]:
    """Take tracked code from Git and published objects from the staged release."""

    Revision(revision)
    source = subprocess.check_output(["git", "archive", "--format=zip", revision], cwd=ROOT)

    with ZipFile(io.BytesIO(source)) as repo:
        if repo.comment != revision.encode():
            raise ValueError("Unexpected source revision")

        files = {"source/" + item.filename: repo.read(item) for item in repo.infolist() if not item.is_dir()}

    paths = [dist / "server.json", dist / "function.zip"]
    gateway = dist / "gateway.json"

    if gateway.exists():
        paths.append(gateway)

    for folder in ("public", "paid"):
        root = dist / folder

        if root.is_symlink() or not root.is_dir():
            raise ValueError("Missing or linked object root")

        paths.extend(root.rglob("*"))

    size = sum(map(len, files.values()))

    for path in paths:
        if path.is_symlink():
            raise ValueError("Linked object")

        if path.is_dir():

            continue

        size += path.stat().st_size

        if size > LIMIT or not path.is_file():
            raise ValueError("Invalid or oversized pilot input")

        files["objects/" + path.relative_to(dist).as_posix()] = path.read_bytes()

    CheckRelease(files)

    return files


class ReadOnly:
    """Read an existing pilot database without initializing a missing table or file."""

    def __init__(self, path: Path):
        """Use a file URI so the driver enforces read-only access."""

        self.uri = path.resolve().as_uri() + "?mode=ro"

    def Run(self, operation):
        """Read orders and encrypted progress at one SQLite snapshot."""

        with closing(sqlite3.connect(self.uri, uri=True)) as db:
            db.execute("BEGIN")

            return operation(LocalTx(db))


def CheckOrders(orders: list[dict]) -> set[str]:
    """Keep only well-formed pilot records and return the invoices eligible for progress."""

    fields = {"id", "course", "amount", "mode", "status"}
    invoices = set()
    indexes = set()
    paid = set()

    if not isinstance(orders, list) or len(orders) > 500:
        raise ValueError("Invalid order inventory")

    for order in orders:
        if (not isinstance(order, dict) or not fields <= order.keys() <= fields | {"hash", "email_tag", "email_consent"}
                or not isinstance(order["id"], str) or not re.fullmatch("[0-9]{9}", order["id"])
                or order["id"] in invoices or order["mode"] not in ("local", "robokassa-test")
                or order["mode"] == "robokassa-test" and len(orders) != 1
                or (order["course"], order["amount"]) != ("zero", "10.00")
                or order["status"] not in ("pending", "paid", "revoked", "failed")):
            raise ValueError("Invalid pilot order")

        invoices.add(order["id"])

        if order["status"] == "paid":
            paid.add(order["id"])

        elif set(order) != fields:
            raise ValueError("Unexpected recovery state")

        if "email_tag" in order or "email_consent" in order:
            consent = order.get("email_consent")

            if (not {"hash", "email_tag"} <= order.keys() or not isinstance(consent, dict)
                    or set(consent) != {"version", "confirmed"} or type(consent["confirmed"]) is not int
                    or consent["confirmed"] <= 0 or not isinstance(consent["version"], str)
                    or not re.fullmatch("[0-9]{4}-[0-9]{2}-[0-9]{2}", consent["version"])):
                raise ValueError("Invalid email consent")

        for field in ("hash", "email_tag"):
            if field in order:
                digest = order[field]

                if (not isinstance(digest, str) or not re.fullmatch("[0-9a-f]{64}", digest)
                        or (field, digest) in indexes):
                    raise ValueError("Invalid recovery index")

                indexes.add((field, digest))

    return paid


def CheckPacket(packet: dict, revision: int) -> None:
    """Require the selected revision and the same opaque envelope shape in both directions."""

    if (type(revision) is not int or revision < 1 or not isinstance(packet, dict)
            or set(packet) != {"revision", "packet"} or type(packet["revision"]) is not int
            or packet["revision"] != revision or not isinstance(packet["packet"], str)):
        raise ValueError("Missing or changed progress")

    data = base64.b64decode(packet["packet"], validate=True)

    if not 46 <= len(data) <= 11500 or data[0] != 1:
        raise ValueError("Incomplete encrypted progress")


def Snapshot(tx, selected: dict[str, int]) -> dict:
    """Read orders and explicitly selected packet revisions in one transaction."""

    orders = tx.Orders()
    paid = CheckOrders(orders)
    marker = tx.Get("stage:ordered")

    if marker is not None and (marker is not True or len(orders) != 1 or orders[0]["mode"] != "robokassa-test"):
        raise ValueError("Unreconciled test attempt")

    packets = {}

    if not isinstance(selected, dict) or not selected.keys() <= paid:
        raise ValueError("Invalid progress selection")

    for invoice, revision in selected.items():
        packet = tx.Get("progress:" + invoice)
        CheckPacket(packet, revision)
        packets[invoice] = packet

    return {"schema": 1, "orders": orders, "progress": packets}


def Guide(revision: str) -> bytes:
    """Include recovery instructions even when the primary service is unavailable."""

    return f"""# Isolated recovery of Academy at {revision}

1. Verify the encrypted copy against its independently retained SHA-256 and expected commit.
   Work offline with the recovery identity on a separate host. Keep checkout and traffic disabled.
2. On a restricted volume inspect source/infra and schema.json. Recreate an empty isolated
   environment and verify every file against manifest.json before using any material.
3. Reconcile data.json orders with an independent current ledger including refunds,
   key rotations and revoked access. Follow source/docs/operations.md. Never import sessions.
4. Restore only reconciled orders. Keep progress packets encrypted and separate from grants.
   Check the selected revisions and the private objects before testing access and denial.
5. Record the last recovered operation and elapsed time. Stop before any cutover.
""".encode()


def Seal(store, dist: Path, inventory: dict, selected: dict, recipient: str) -> bytes:
    """Check release provenance and encrypt in memory using only the public recipient."""

    public = pyrage.x25519.Recipient.from_str(recipient)
    revision = inventory["revision"]
    files = Assets(revision, dist)

    if Versions(files) != inventory["versions"]:
        raise ValueError("Missing, changed or unexpected release object")

    snapshot = store.Run(lambda tx: Snapshot(tx, selected))
    courses = {course["id"] for course in json.loads(files["objects/server.json"])["courses"]}

    if any(order["course"] not in courses for order in snapshot["orders"]):
        raise ValueError("Order references a missing course")

    files["schema.json"] = Encode(SCHEMA)
    files["data.json"] = Encode(snapshot)
    files["RECOVERY.md"] = Guide(revision)
    manifest = dict(format=1, revision=revision, orders=len(snapshot["orders"]), selected=selected,
                    sha256=Versions(files))
    files["manifest.json"] = Encode(manifest)
    stream = io.BytesIO()

    with ZipFile(stream, "w", compression=ZIP_STORED) as archive:
        for path, data in files.items():
            archive.writestr(path, data)

    if stream.tell() > LIMIT:
        raise ValueError("Pilot archive too large")

    return pyrage.encrypt(stream.getvalue(), [public])


def Publish(target: Path, data: bytes) -> str:
    """Read back the staged ciphertext and publish once without replacing a prior copy."""

    digest = Digest(data)

    with tempfile.TemporaryDirectory(dir=target.parent) as temp:
        stage = Path(temp) / "copy"
        stage.write_bytes(data)

        if Digest(stage.read_bytes()) != digest:
            raise ValueError("Incomplete destination write")

        os.link(stage, target)

    return digest


def OpenVerified(data: bytes, digest: str, revision: str, identity: str) -> tuple[dict, dict[str, bytes]]:
    """Return only the authenticated in-memory members inspected by the verifier."""

    Revision(revision)

    if len(data) > LIMIT + 65536 or Digest(data) != digest:
        raise ValueError("Unexpected encrypted archive")

    secret = pyrage.x25519.Identity.from_str(identity)
    payload = pyrage.decrypt(data, [secret])

    with ZipFile(io.BytesIO(payload)) as archive:
        files: dict[str, bytes] = {}

        for item in archive.infolist():
            name = item.filename

            if (name in files or item.compress_type != ZIP_STORED or item.is_dir()
                    or "\\" in name or ":" in name or {"", ".", ".."}.intersection(name.split("/"))):
                raise ValueError("Unexpected archive member")

            files[name] = archive.read(item)

    manifest = Decode(files.pop("manifest.json"))

    if (not isinstance(manifest, dict) or set(manifest) != {"format", "revision", "sha256", "selected", "orders"}
            or type(manifest["format"]) is not int or type(manifest["orders"]) is not int
            or manifest["format"] != 1 or manifest["revision"] != revision or manifest["sha256"] != Versions(files)
            or files["schema.json"] != Encode(SCHEMA) or files["RECOVERY.md"] != Guide(revision)):
        raise ValueError("Inconsistent backup manifest")

    CheckRelease(files)
    snapshot = Decode(files["data.json"])

    if (not isinstance(snapshot, dict) or set(snapshot) != {"schema", "orders", "progress"}
            or type(snapshot["schema"]) is not int or snapshot["schema"] != 1):
        raise ValueError("Unexpected backup schema")

    packets = snapshot["progress"]
    orders = snapshot["orders"]
    paid = CheckOrders(orders)
    selected = manifest["selected"]

    if (len(orders) != manifest["orders"] or not isinstance(packets, dict) or not isinstance(selected, dict)
            or not packets.keys() == selected.keys() <= paid):
        raise ValueError("Inconsistent backup records")

    for invoice, revision_number in selected.items():
        CheckPacket(packets[invoice], revision_number)

    return manifest, files


def Verify(data: bytes, digest: str, revision: str, identity: str) -> dict:
    """Verify on the recovery host without extracting files or granting access."""

    manifest, _ = OpenVerified(data, digest, revision, identity)

    return manifest


def Main() -> None:
    """Keep the age identity file exclusive to the independent verification command."""

    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    pin = commands.add_parser("inventory")
    pin.add_argument("revision")
    pin.add_argument("output", type=Path)
    create = commands.add_parser("create")
    create.add_argument("inventory", type=Path)
    create.add_argument("output", type=Path)
    create.add_argument("--selection", type=Path)
    source = create.add_mutually_exclusive_group(required=True)
    source.add_argument("--db", type=Path)
    source.add_argument("--ydb", action="store_true")
    verify = commands.add_parser("verify")
    verify.add_argument("archive", type=Path)
    verify.add_argument("revision")
    verify.add_argument("sha256")
    verify.add_argument("--identity", type=Path, required=True)
    args = parser.parse_args()

    if args.action == "inventory":
        files = Assets(args.revision, DIST)
        Publish(args.output, Encode(dict(revision=args.revision, versions=Versions(files))))
        print("Release inventory recorded.")

    elif args.action == "create":
        inventory = Decode(args.inventory.read_bytes())
        selected = Decode(args.selection.read_bytes()) if args.selection else {}
        store: ReadOnly | Ydb

        if args.ydb:
            store = Ydb(os.environ["ACADEMY_YDB"])

        else:
            if not args.db.is_file():
                raise ValueError("Missing pilot database")

            store = ReadOnly(args.db)

        sealed = Seal(store, DIST, inventory, selected, os.environ["ACADEMY_RECIPIENT"])
        print(Publish(args.output, sealed))

    else:
        identity, = [line.strip() for line in args.identity.read_text(encoding="utf-8").splitlines()
                     if line.strip() and not line.startswith("#")]

        with args.archive.open("rb") as source_file:
            Verify(source_file.read(LIMIT + 65537), args.sha256, args.revision, identity)

        print("Backup verified.")


if __name__ == "__main__":
    try:
        Main()

    except Exception:
        raise SystemExit("Backup check failed. No verification result issued.") from None
