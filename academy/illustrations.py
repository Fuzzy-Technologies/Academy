"""Verify explicitly approved local figures for a temporary author preview."""

import hashlib
import re
import sys
from io import BytesIO
from pathlib import Path

from .build import Select
from .identity import CheckId
from .rehearsal import Plain, PrivateJson

MAX_BYTES = 16 * 1024 * 1024
MAX_PIXELS = 16_000_000
MARKER = re.compile(r"^\[\[figure:([a-z][a-z0-9-]{0,39})\]\]$", re.MULTILINE)


class FigureError(ValueError):
    """Report only a validated ID and a fixed diagnostic to the local author."""


def PreparePng(source: Path, destination: Path, key: str, expected: str) -> bool:
    """Verify the exact source bytes and encode a single raster without source metadata."""

    if not isinstance(expected, str) or not re.fullmatch("[a-f0-9]{64}", expected):
        raise FigureError(f"{key}: expected a lowercase PNG SHA-256")

    if not source.exists():
        print(f"Missing preview PNG for {key}. Showing a text alternative.", file=sys.stderr)
        return False

    if not source.is_file() or source.stat().st_size > MAX_BYTES:
        raise FigureError(f"{key}: expected a regular PNG up to 16 MiB")

    with source.open("rb") as stream:
        raw = stream.read(MAX_BYTES + 1)

    if len(raw) > MAX_BYTES or hashlib.sha256(raw).hexdigest() != expected:
        raise FigureError(f"{key}: PNG SHA-256 mismatch")

    try:
        from PIL import Image

    except ImportError as error:
        raise FigureError("Install requirements-build.txt for PNG previews") from error

    try:
        with Image.open(BytesIO(raw), formats=["PNG"]) as image:
            if image.width * image.height > MAX_PIXELS or getattr(image, "is_animated", False):
                raise FigureError(f"{key}: expected a single PNG frame up to 16 megapixels")

            image.verify()

        with Image.open(BytesIO(raw), formats=["PNG"]) as image:
            pixels = image.convert("RGBA")
            pixels.info.clear()

    except (OSError, SyntaxError, Image.DecompressionBombError) as error:
        raise FigureError(f"{key}: invalid PNG") from error

    destination.parent.mkdir(parents=True, exist_ok=True)
    pixels.save(destination, format="PNG")

    return True


class Illustrations:
    """Consume each local allowlist entry exactly once at its declared location."""

    def __init__(self, folder: Path, slug: str, private: Path):
        """Keep the original register and all editorial files outside the student build."""

        registry = Plain(folder / "figures.json")
        self.entries = PrivateJson(registry) if registry.exists() else {}
        self.source = Plain(folder / "figures")
        self.destination = private / "figures"
        self.slug = slug

    def Attach(self, step: str, page: dict) -> None:
        """Publish only presentation fields and a reference within the current page."""

        items = page.pop("figures", [])

        if not isinstance(items, list):
            raise FigureError("Expected a list of figure IDs")

        figures = []
        inline = set()

        for item in items:
            key = CheckId(item)
            entry = self.entries.pop(key, None)

            if not isinstance(entry, dict):
                raise FigureError(f"{key}: unknown or repeated figure")

            if entry.get("approval") != "preview":
                raise FigureError(f"{key}: rights not approved for preview")

            Select(entry, "course step page position alt caption approval sha256")

            if (entry["course"], entry["step"], entry["page"]) != (self.slug, step, page["id"]):
                raise FigureError(f"{key}: different course, step or page")

            position = entry["position"]

            if position not in ("before", "after", "inline"):
                raise FigureError(f"{key}: invalid figure position")

            if position == "inline":
                inline.add(key)

            for name in ("alt", "caption"):
                Select(entry[name], "en ru")

            available = PreparePng(Plain(self.source / f"{key}.png"),
                                   self.destination / step / page["id"] / f"{key}.png", key, entry["sha256"])
            figures.append(dict(id=key, position=position, alt=entry["alt"], caption=entry["caption"],
                                available=available))

        for text in page["text"].values():
            markers = MARKER.findall(text)

            if set(markers) != inline or len(markers) != len(inline) or text.count("[[figure:") != len(markers):
                raise FigureError("Expected one matching standalone marker per inline figure in each language")

        if figures:
            page["figures"] = figures

    def Finish(self) -> None:
        """Reject dangling references and unused assets instead of silently publishing them."""

        if self.entries:
            raise FigureError("Unreferenced entry in figures.json")
