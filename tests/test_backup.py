"""Rehearse the portable pilot backup with an ephemeral recipient and no external destinations."""

import base64
import io
import json
import shutil
import subprocess
import sys
from types import SimpleNamespace
from zipfile import ZipFile

import pyrage
import pytest
from test_contract import Client

from academy.api import Progress
from academy.backup import Assets, Digest, Main, Publish, ReadOnly, Seal, Snapshot, Verify, Versions
from academy.build import DIST, ROOT
from academy.cloud import YdbTx
from academy.maintenance import Export, Revoke


@pytest.fixture(name="pilot")
def Pilot(tmp_path):
    """Issue a synthetic grant and an opt-in opaque progress packet."""

    db = tmp_path / "pilot.db"
    client = Client(db)
    token = client.Buy()
    packet = base64.b64encode(b"\x01" + bytes(60)).decode()
    order, = Export(client.api.db)["orders"]
    # A legacy packet may predate the local-only demo policy.
    data = dict(revision=0, packet=packet)
    assert client.api.db.Run(lambda tx: Progress(tx, order["id"], "save", data)).status == 200
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    identity = pyrage.x25519.Identity.generate()

    return SimpleNamespace(db=db, client=client, token=token, packet=packet, order=order, revision=revision,
                           identity=identity, recipient=str(identity.to_public()))


def test_BackupRoundTrip(pilot, tmp_path, monkeypatch, capsys):
    """Check all three commands and independently inspect each encrypted member."""

    def Run(*args):
        """Pass only paths and public values on the command line."""

        monkeypatch.setattr(sys, "argv", ["backup", *map(str, args)])
        Main()

        return capsys.readouterr().out.strip()

    target = tmp_path / "independent"
    target.mkdir()
    inventory = tmp_path / "inventory.json"
    selection = tmp_path / "selection.json"
    selection.write_text(json.dumps({pilot.order["id"]: 1}))
    output = target / "pilot.age"
    monkeypatch.setenv("ACADEMY_RECIPIENT", pilot.recipient)
    Run("inventory", pilot.revision, inventory)
    digest = Run("create", inventory, output, "--db", pilot.db, "--selection", selection)
    data = output.read_bytes()
    assert data.startswith(b"age-encryption.org/v1") and digest == Digest(data)
    assert list(target.iterdir()) == [output]
    assert b"manifest.json" not in data and pilot.packet.encode() not in data
    identity = tmp_path / "offline.key"
    identity.write_text("# ephemeral\n" + str(pilot.identity) + "\n")
    monkeypatch.delenv("ACADEMY_RECIPIENT")
    assert Run("verify", output, pilot.revision, digest, "--identity", identity) == "Backup verified."
    payload = pyrage.decrypt(data, [pilot.identity])

    with ZipFile(io.BytesIO(payload)) as archive:
        files = {path: archive.read(path) for path in archive.namelist()}

    manifest = json.loads(files.pop("manifest.json"))
    assert manifest["sha256"] == Versions(files)
    assert manifest["selected"] == {pilot.order["id"]: 1}
    assert b"Isolated recovery" in files["RECOVERY.md"]
    assert files["source/infra/main.tf"] and files["source/academy/api.py"]
    assert files["objects/paid/zero/beacon-en.ipynb"] == (DIST / "paid/zero/beacon-en.ipynb").read_bytes()
    assert json.loads(files["data.json"]) == dict(schema=1, orders=[pilot.order], progress={
        pilot.order["id"]: dict(revision=1, packet=pilot.packet)
    })
    assert pilot.token.encode() not in payload and str(pilot.identity).encode() not in payload

    with pytest.raises(FileExistsError):
        Publish(output, b"incomplete")

    assert output.read_bytes() == data

    with pytest.raises(ValueError, match="encrypted archive"):
        Verify(data[:-1], digest, pilot.revision, str(pilot.identity))

    with pytest.raises(pyrage.DecryptError):
        Verify(data, digest, pilot.revision, str(pyrage.x25519.Identity.generate()))

    with pytest.raises(ValueError, match="manifest"):
        Verify(data, digest, "0" * 40, str(pilot.identity))

    modified = io.BytesIO()

    with ZipFile(modified, "w") as archive:
        for path, content in files.items():
            archive.writestr(path, b"changed" if path.endswith("beacon-en.ipynb") else content)

        archive.writestr("manifest.json", json.dumps(manifest))

    changed = pyrage.encrypt(modified.getvalue(), [pilot.identity.to_public()])

    with pytest.raises(ValueError, match="manifest"):
        Verify(changed, Digest(changed), pilot.revision, str(pilot.identity))


def test_ReleaseInventory(pilot, tmp_path):
    """A missing or changed private object cannot silently become the new baseline."""

    dist = tmp_path / "release"

    for folder in ("public", "paid"):
        shutil.copytree(DIST / folder, dist / folder)

    for name in ("server.json", "function.zip", "authorizer.zip", "gateway.json"):
        shutil.copy(DIST / name, dist / name)

    inventory = dict(revision=pilot.revision, versions=Versions(Assets(pilot.revision, dist)))
    path = dist / "paid/zero/drift-ru.ipynb"
    path.write_bytes(b"modified")
    target = tmp_path / "result.age"

    with pytest.raises(ValueError, match="release object"):
        Publish(target, Seal(ReadOnly(pilot.db), dist, inventory, {}, pilot.recipient))

    path.unlink()

    with pytest.raises(ValueError, match="course object"):
        Assets(pilot.revision, dist)

    with pytest.raises(ValueError, match="commit"):
        Assets("develop", dist)

    assert not target.exists()


def test_ConsistentSelection(pilot, tmp_path):
    """Reject missing packets, changed revisions, truncation and revoked access."""

    invoice = pilot.order["id"]
    store = ReadOnly(pilot.db)
    assert store.Run(lambda tx: Snapshot(tx, {}))["progress"] == {}
    target = tmp_path / "pilot.age"
    inventory = dict(revision=pilot.revision, versions=Versions(Assets(pilot.revision, DIST)))

    with pytest.raises(ValueError, match="changed progress"):
        Publish(target, Seal(store, DIST, inventory, {invoice: 2}, pilot.recipient))

    assert not target.exists()
    pilot.client.api.db.Run(lambda tx: tx.Put("progress:" + invoice, dict(revision=1, packet="AA==")))

    with pytest.raises(ValueError, match="Incomplete encrypted"):
        store.Run(lambda tx: Snapshot(tx, {invoice: 1}))

    pilot.client.api.db.Run(lambda tx: Revoke(tx, invoice))

    with pytest.raises(ValueError, match="selection"):
        store.Run(lambda tx: Snapshot(tx, {invoice: 1}))

    result = SimpleNamespace(truncated=True, rows=[])
    tx = YdbTx(None, SimpleNamespace(execute=lambda query: [result]))

    with pytest.raises(ValueError, match="paginated"):
        Snapshot(tx, {})
