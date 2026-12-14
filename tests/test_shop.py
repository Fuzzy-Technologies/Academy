"""Check the pinned company catalog and protect the working shop on failure."""

import hashlib
import json
import shutil
from copy import deepcopy
from pathlib import Path

import pytest

from academy import shop
from academy.build import DIST, ROOT, Build, Read, Write


@pytest.fixture(name="catalog")
def Catalog():
    """Use the verified company files independently of the generated storefront."""

    lock = Read(shop.LOCK)
    source = f"{shop.SOURCE}{lock['revision']}/store/"
    raw = shop.Download(source + "catalog.v1.json")
    schema = shop.Download(source + "schema.v1.json")
    assert hashlib.sha256(raw).hexdigest() == lock["sha256"]
    assert hashlib.sha256(schema).hexdigest() == shop.SCHEMA_SHA256
    data = shop.Decode(raw)
    assert data["version"] == lock["version"]

    return data, shop.Decode(schema), lock


def test_ShopCatalog(catalog):
    """Compare every public field and ordered purchase choice directly with the pinned source."""

    data, schema, lock = catalog
    shop.Validate(data, schema)
    public = DIST / "public"
    view = Read(public / "shop.json")
    assert view["shop_url"] == data["shop"]["url"]
    assert {lang: ui["shop_label"] for lang, ui in view["ui"].items()} == data["shop"]["label"]
    selected = [item for item in sorted(data["items"], key=lambda row: row["order"])
                if item["id"] in lock["ids"] or item["category"] in lock["categories"]]
    active = [item for item in selected if item.get("sale_status", "active") == "active"]
    assert active
    mapping = Read(ROOT / "assets/shop-images.json")
    files = []

    for item, source in zip(view["items"], active, strict=True):
        for key in ("id", "title", "subtitle", "kind", "author", "description"):
            assert item[key] == source[key]

        cover = source["cover"]
        assert item["cover_original"] == cover["url"]
        assert (item["cover_width"], item["cover_height"]) == (cover["width"], cover["height"])
        images = [item["cover"]]

        for image, photo in zip(item.get("gallery", []), source.get("gallery", []), strict=True):
            assert image["original"] == photo["url"]

            for key in ("caption", "width", "height"):
                assert image[key] == photo[key]

            images.append(image["image"])

        assert images == [entry["file"] for entry in mapping[item["id"]]]
        files.extend(images)
        formats = sorted((row for row in source["formats"] if row["enabled"]), key=lambda row: row["order"])

        for offer, edition in zip(item["offers"], formats, strict=True):
            assert offer["enabled"] and "direct" not in offer
            assert offer["id"] == edition["id"] and offer["title"] == edition["title"]
            assert offer.get("note") == edition.get("note")
            sellers = sorted((link for link in edition["links"] if link["enabled"]), key=lambda link: link["order"])
            # Compare per format, including any URL also used by a different edition.
            assert offer["links"] == [
                dict(url=link["url"], label=link["label"], channel=link["channel"]) for link in sellers
            ]

    assert sorted(files) == sorted(p.name for p in public.glob("journal-*.webp"))

    for name in files:
        assert (public / name).read_bytes() == (ROOT / "web" / name).read_bytes()

    for item in selected:
        item["sale_status"] = "active"

    restored = shop.Select(data, lock)
    assert [row["id"] for row in restored["items"]] == [row["id"] for row in selected]


@pytest.mark.parametrize("kind", ["cover", "gallery"])
def test_ShopProportions(catalog, tmp_path, monkeypatch, kind):
    """Reject a validly hashed, distorted image on both update paths without losing good output."""

    data, schema, lock = catalog
    monkeypatch.setattr(shop, "LOCK", tmp_path / "store.lock.json")
    Write(shop.LOCK, lock)
    dist = tmp_path / "output"
    Build(dist=dist, runtime=False)
    before = {p.relative_to(dist): p.read_bytes() for p in dist.rglob("*") if p.is_file()}
    previous = shop.LOCK.read_bytes()
    item = next(row for row in data["items"] if row.get("gallery"))
    photo = item["cover"] if kind == "cover" else item["gallery"][0]
    photo["height"] *= 2
    shop.Validate(data, schema)
    raw = json.dumps(data).encode()
    trusted = shop.Download(f"{shop.SOURCE}{lock['revision']}/store/schema.v1.json")
    monkeypatch.setattr(shop, "Download", lambda url: trusted if url.endswith("/schema.v1.json") else raw)

    with pytest.raises(ValueError, match="aspect ratio"):
        shop.Pin("c" * 40)

    assert shop.LOCK.read_bytes() == previous
    # Simulate receiving a reviewed digest from another workstation.
    Write(shop.LOCK, dict(lock, sha256=hashlib.sha256(raw).hexdigest()))

    with pytest.raises(ValueError, match="aspect ratio"):
        Build(dist=dist, runtime=False)

    assert before == {p.relative_to(dist): p.read_bytes() for p in dist.rglob("*") if p.is_file()}


def test_ShopSelection(catalog):
    """Exercise union selection, stable sorting, explicit withdrawal, restoration and disabled choices."""

    data, schema, lock = catalog
    book, other = data["items"][:2]
    book["category"] = "fixture"
    book["order"] = max(row["order"] for row in data["items"]) + 1
    lock.update(ids=[other["id"], book["id"]], categories=["fixture"])
    book["sale_status"] = "withdrawn"
    other["sale_status"] = "active"
    assert [row["id"] for row in shop.Select(data, lock)["items"]] == [other["id"]]

    with pytest.raises(ValueError, match="Empty"):
        shop.Select(data, dict(ids=[book["id"]], categories=["fixture"]))

    del book["sale_status"]
    lock["ids"] = [other["id"]]
    original = shop.Select(data, lock)
    assert [row["id"] for row in original["items"]] == [other["id"], book["id"]]
    book["formats"].reverse()
    edition = book["formats"][-1]
    edition["links"].reverse()
    edition["links"].insert(0, dict(edition["links"][0], enabled=False, order=9999))
    book["formats"].append(dict(id="hidden", title=edition["title"], enabled=False, order=9999, links=edition["links"]))
    data["items"].reverse()
    shop.Validate(data, schema)
    assert shop.Select(data, lock) == original

    for ids, categories in (([], []), (["absent"], []), ([], ["missing"])):
        with pytest.raises(ValueError):
            shop.Select(data, dict(ids=ids, categories=categories))


def test_ShopContract(catalog):
    """Refuse invalid inputs even if a new revision has a matching data digest."""

    data, schema, lock = catalog

    for mutate in (
        lambda item: item.update(sale_status="unknown"),
        lambda item: item["title"].pop("ru"),
        lambda item: item["cover"]["previews"].reverse(),
        lambda item: item["formats"].append(item["formats"][0]),
        lambda item: item["formats"][0]["links"][0].update(url="https://example.test/"),
        lambda item: item["formats"][0].update(direct=dict(enabled=True, offer_id="new", fulfillment="shipping")),
    ):
        candidate = deepcopy(data)
        mutate(candidate["items"][0])

        with pytest.raises(ValueError):
            shop.Validate(candidate, schema)

    for rows in (data["items"][0]["formats"][0]["links"], data["items"][0]["formats"]):
        for row in rows:
            row["enabled"] = False

        with pytest.raises(ValueError, match="Missing enabled"):
            shop.Select(data, lock)


def test_ShopFailurePreservesBuild(catalog, tmp_path, monkeypatch):
    """Invalid shop inputs must leave the entire previous publication in place."""

    _, _, lock = catalog
    dist = tmp_path / "output"
    Build(dist=dist, runtime=False)
    before = {p.relative_to(dist): p.read_bytes() for p in dist.rglob("*") if p.is_file()}
    monkeypatch.setattr(shop, "LOCK", tmp_path / "store.lock.json")
    download = shop.Download

    def Attempt(candidate, pattern):
        """Keep all previous public, server and private bytes unchanged on failure."""

        Write(shop.LOCK, candidate)

        with pytest.raises(ValueError, match=pattern):
            Build(dist=dist, runtime=False)

        assert before == {p.relative_to(dist): p.read_bytes() for p in dist.rglob("*") if p.is_file()}

    Attempt(dict(lock, revision="master"), "full company commit")
    Attempt(dict(lock, sha256="0" * 64), "Catalog SHA-256")
    Attempt(dict(lock, version="1.0.0"), "version mismatch")
    Attempt(dict(lock, ids=[], categories=[]), "Empty")
    monkeypatch.setattr(shop, "Download", lambda url: b"{}")
    Attempt(lock, "schema SHA-256")
    raw = b'{"bad":'

    def Corrupt(url):
        """Pass the byte check but fail the JSON parser."""

        return download(url) if url.endswith("/schema.v1.json") else raw

    monkeypatch.setattr(shop, "Download", Corrupt)
    Attempt(dict(lock, sha256=hashlib.sha256(raw).hexdigest()), "Expecting value")
    raw = b'{"version":"1.0.0","version":"1.1.0"}'
    Attempt(dict(lock, sha256=hashlib.sha256(raw).hexdigest()), "Duplicate JSON")
    Write(shop.LOCK, lock)
    monkeypatch.setattr(shop, "Download", download)
    monkeypatch.setattr(shop, "ROOT", tmp_path)
    shutil.copytree(ROOT / "assets", tmp_path / "assets")
    (tmp_path / "web").mkdir()

    with pytest.raises(FileNotFoundError, match="webp"):
        Build(dist=dist, runtime=False)

    assert before == {p.relative_to(dist): p.read_bytes() for p in dist.rglob("*") if p.is_file()}
    first = Read(dist / "public/shop.json")["items"][0]["cover"]
    (tmp_path / "web" / first).write_bytes(b"damaged")
    Attempt(lock, "Changed Academy WebP")


def test_ShopPublishRollback(tmp_path, monkeypatch):
    """Restore the old tree if the platform refuses to install a valid staged directory."""

    dist = tmp_path / "output"
    dist.mkdir()
    (dist / "existing").write_bytes(b"last known good")
    rename = Path.rename

    def RejectStage(path, target):
        """Refuse only the promotion and allow recovery of the previous directory."""

        if target == dist and (path / "public/shop.json").exists():
            raise PermissionError("busy")

        return rename(path, target)

    monkeypatch.setattr(Path, "rename", RejectStage)

    with pytest.raises(PermissionError, match="busy"):
        Build(dist=dist, runtime=False)

    assert (dist / "existing").read_bytes() == b"last known good"
    assert list(tmp_path.iterdir()) == [dist]


def test_ShopPin(catalog, tmp_path, monkeypatch):
    """Allow only exact immutable URLs. A failed upgrade leaves the previous pin untouched."""

    data, _, lock = catalog
    monkeypatch.setattr(shop, "LOCK", tmp_path / "store.lock.json")
    Write(shop.LOCK, lock)
    previous = shop.LOCK.read_bytes()
    proposed = "c" * 40
    source = f"{shop.SOURCE}{lock['revision']}/store/"
    trusted = shop.Download(source + "schema.v1.json")
    data["version"] = "1.2.0"
    raw = json.dumps(data).encode()
    calls = []

    def ReadProposed(url):
        """Supply only synthetic responses from the exact proposed revision."""

        calls.append(url)
        assert url.startswith(f"{shop.SOURCE}{proposed}/store/")

        return trusted if url.endswith("/schema.v1.json") else raw

    monkeypatch.setattr(shop, "Download", ReadProposed)

    with pytest.raises(ValueError, match="full company commit"):
        shop.Pin("latest")

    assert not calls
    monkeypatch.setattr(shop, "Download", lambda url: b"{}")

    with pytest.raises(ValueError, match="schema SHA-256"):
        shop.Pin(proposed)

    assert shop.LOCK.read_bytes() == previous
    monkeypatch.setattr(shop, "Download", ReadProposed)
    shop.Pin(proposed)
    assert Read(shop.LOCK) == dict(lock, revision=proposed, sha256=hashlib.sha256(raw).hexdigest(), version="1.2.0")
    assert len(calls) == 2


def test_ShopOffline(tmp_path, monkeypatch):
    """An unavailable immutable source cannot be replaced by old cards or a branch tip."""

    lock = Read(shop.LOCK)
    lock["revision"] = "b" * 40
    monkeypatch.setattr(shop, "LOCK", tmp_path / "store.lock.json")
    Write(shop.LOCK, lock)
    calls = []

    def Offline(url, timeout):
        """Keep the request local and simulate an outage on all retries."""

        calls.append(url)
        raise TimeoutError

    monkeypatch.setattr(shop.urllib.request, "urlopen", Offline)
    monkeypatch.setattr(shop.time, "sleep", lambda delay: None)
    dist = tmp_path / "previous"
    dist.mkdir()
    (dist / "keep").write_bytes(b"previous artifact")

    with pytest.raises(ValueError, match="unavailable"):
        Build(dist=dist, runtime=False)

    assert (dist / "keep").read_bytes() == b"previous artifact"
    assert not (dist / "public").exists()
    assert calls == [f"{shop.SOURCE}{lock['revision']}/store/schema.v1.json"] * 3
