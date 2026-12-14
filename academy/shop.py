"""Build the Academy shop from a reviewed company catalog. No checkout or learner data."""

import argparse
import hashlib
import json
import re
import tempfile
import time
import urllib.request
from io import BytesIO
from pathlib import Path

from jsonschema import Draft7Validator, ValidationError
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
LOCK = ROOT / "store.lock.json"
SOURCE = "https://raw.githubusercontent.com/Fuzzy-Technologies/fuzzy-technologies.github.io/"
ORIGINALS = "https://storage.yandexcloud.kz/history-math-media-kz/originals/"
SCHEMA_SHA256 = "897f8d99e00833a0bff85b0d9fb7e6fa87ca842c968d47481ed23d323fb394dc"
MAX_BYTES = 2_000_000


def Download(url):
    """Retry transient transport failures on this exact URL only."""

    for attempt in range(3):
        try:
            with urllib.request.urlopen(url, timeout=20) as response:
                if response.status != 200 or response.geturl() != url:
                    raise ValueError("Unexpected shop response")

                raw = response.read(MAX_BYTES + 1)

            if len(raw) > MAX_BYTES:
                raise ValueError("Shop file exceeds the build limit")

            return raw

        except OSError as error:
            if attempt == 2:
                raise ValueError(f"Shop source unavailable at {url}") from error

            time.sleep(attempt + 1)


def Decode(raw):
    """Reject duplicate fields, including ambiguous sale or enable flags."""

    def Object(pairs):
        """Keep exactly one value for each property."""

        result = dict(pairs)

        if len(result) != len(pairs):
            raise ValueError("Duplicate JSON field in shop input")

        return result

    return json.loads(raw.decode("utf-8"), object_pairs_hook=Object)


def Unique(values, field):
    """Reject collisions instead of silently choosing a winner."""

    if len(set(values)) != len(values):
        raise ValueError(f"Duplicate shop {field}")


def Validate(data, schema):
    """Check the closed Draft 7 contract and cross-record invariants."""

    Draft7Validator.check_schema(schema)

    try:
        Draft7Validator(schema).validate(data)

    except ValidationError as error:
        raise ValueError(f"Invalid company catalog at {error.json_path}") from error

    items = data["items"]
    Unique([item["id"] for item in items], "product ID")
    Unique([item["order"] for item in items], "product order")
    direct = []

    for item in items:
        formats = item["formats"]
        Unique([offer["id"] for offer in formats], "format ID")
        Unique([offer["order"] for offer in formats], "format order")

        for offer in formats:
            Unique([link["order"] for link in offer["links"]], "seller order")

            if "direct" in offer:
                direct.append(offer["direct"]["offer_id"])

        for image in [item["cover"], *item.get("gallery", [])]:
            name = image["url"].split("/")[-1]
            last = 0

            for preview in image["previews"]:
                width = preview["width"]

                if not last < width <= image["width"] or not preview["url"].endswith(f"/{name}-{width}.webp"):
                    raise ValueError(f"Invalid catalog preview for {name}")

                last = width

    Unique(direct, "direct offer ID")


def Enabled(rows):
    """Preserve distinct purchase choices, even when seller URLs coincide."""

    visible = sorted((row for row in rows if row["enabled"]), key=lambda row: row["order"])

    if not visible:
        raise ValueError("Missing enabled format or seller")

    return visible


def Product(item, mapping, public):
    """Match each original to a reviewed local WebP and preserve its display dimensions."""

    product = {key: item[key] for key in ("id", "title", "subtitle", "kind", "author", "description")}
    images = [item["cover"], *item.get("gallery", [])]
    assets = mapping.get(item["id"], [])

    if len(images) != len(assets):
        raise ValueError(f"Missing Academy image mapping for {item['id']}")

    for index, (image, asset) in enumerate(zip(images, assets, strict=True)):
        filename = asset["file"]
        original = ORIGINALS + asset["source"]

        if image["url"] != original or not re.fullmatch(r"journal-[a-z0-9-]+\.webp", filename):
            raise ValueError(f"Unreviewed Academy image for {item['id']}")

        content = (ROOT / "web" / filename).read_bytes()

        if hashlib.sha256(content).hexdigest() != asset["sha256"]:
            raise ValueError(f"Changed Academy WebP {filename}")

        with Image.open(BytesIO(content), formats=("WEBP",)) as preview:
            preview.load()
            # Compare aspect ratios against the decoded preview, allowing 1% for resizing.
            declared = image["width"] * preview.height
            actual = image["height"] * preview.width

            if 100 * abs(declared - actual) > actual:
                raise ValueError(f"Incorrect catalog aspect ratio for {filename}")

        if public is not None:
            (public / filename).write_bytes(content)

        if index:
            product.setdefault("gallery", []).append(dict(image=filename, caption=image["caption"], original=original,
                                                          width=image["width"], height=image["height"]))

        else:
            product.update(cover=filename, cover_width=image["width"], cover_height=image["height"],
                           cover_original=original)

    product["offers"] = []

    for offer in Enabled(item["formats"]):
        result = {key: offer[key] for key in ("id", "enabled", "title", "note") if key in offer}
        result["links"] = [{key: link[key] for key in ("channel", "url", "label")} for link in Enabled(offer["links"])]
        product["offers"].append(result)

    return product


def Select(data, lock, public=None):
    """Apply the Academy selection after schema validation. Withdrawal always wins."""

    items = data["items"]
    ids, categories = lock["ids"], lock["categories"]

    for values, field in ((ids, "id"), (categories, "category")):
        if not isinstance(values, list) or not all(isinstance(value, str) for value in values):
            raise ValueError(f"Invalid shop {field} list")

        Unique(values, field)

        if set(values) - {item[field] for item in items}:
            raise ValueError(f"Unknown shop {field}")

    selected = [item for item in items if item.get("sale_status", "active") == "active"
                and (item["id"] in ids or item["category"] in categories)]

    if not selected:
        raise ValueError("Empty Academy shop selection")

    mapping = Decode((ROOT / "assets/shop-images.json").read_bytes())
    shop = data["shop"]
    ui = {
        "ru": dict(shop_label=shop["label"]["ru"], cover_label="Обложка: ", editions_label="Где купить"),
        "en": dict(shop_label=shop["label"]["en"], cover_label="Cover: ", editions_label="Where to buy"),
    }

    return dict(shop_url=shop["url"], ui=ui,
                items=[Product(item, mapping, public) for item in sorted(selected, key=lambda row: row["order"])])


def Load(public=None, pin=None):
    """Verify both files before staging the local shop or preparing a new lock."""

    lock = Decode(LOCK.read_bytes())
    revision = lock["revision"] if pin is None else pin

    if not isinstance(revision, str) or not re.fullmatch("[a-f0-9]{40}", revision):
        raise ValueError("The shop requires a full company commit SHA")

    source = f"{SOURCE}{revision}/store/"
    schema = Download(source + "schema.v1.json")

    if hashlib.sha256(schema).hexdigest() != SCHEMA_SHA256:
        raise ValueError("Unreviewed shop schema SHA-256")

    raw = Download(source + "catalog.v1.json")
    digest = hashlib.sha256(raw).hexdigest()

    if pin is None and lock["sha256"] != digest:
        raise ValueError("Catalog SHA-256 mismatch")

    data = Decode(raw)
    Validate(data, Decode(schema))

    if pin is None and lock["version"] != data["version"]:
        raise ValueError("Catalog version mismatch")

    view = Select(data, lock, public)
    lock.update(revision=revision, version=data["version"], sha256=digest)

    return view, lock


def Pin(revision):
    """Replace only the lock, and only after the entire proposed selection passes."""

    _, lock = Load(pin=revision)

    with tempfile.TemporaryDirectory(dir=LOCK.parent) as temp:
        path = Path(temp) / LOCK.name
        path.write_bytes((json.dumps(lock, indent=2) + "\n").encode())
        path.replace(LOCK)

    print(f"Pinned company catalog {lock['version']} at {revision}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pin", required=True, metavar="COMMIT")
    Pin(parser.parse_args().pin)
