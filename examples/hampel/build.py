"""Assemble the standalone Hampel lab and Python notebook from pinned assets."""

import base64
import csv
import gzip
import hashlib
import html
import json
import math
import re
import tarfile
import urllib.request
from pathlib import Path
from tempfile import TemporaryDirectory

from academy.build import ROOT, Runtime, Typesetting

SOURCE = Path(__file__).resolve().parent
DEST = SOURCE / "build"
CACHE = ROOT / ".cache"
RUNTIME_NOTICES = (
    ("Pyodide", "0.27.7", "pyodide/pyodide/0.27.7", "1f256ecad192880510e84ad60474eab7589218784b9a50bc7ceee34c2b91f1d5"),
    ("CPython", "3.12.7", "python/cpython/v3.12.7", "3b2f81fe21d181c499c59a256c8e1968455d6689d269aa85373bfb6af41da3bf"),
)


def Cells() -> dict[str, str]:
    """Keep the code cells in source order without the CPython setup header."""

    cells = {}
    for cell in (SOURCE / "cells.py").read_text(encoding="utf-8").split("# %% ")[1:]:
        key, _, code = cell.partition("\n")
        key, code = key.strip(), code.strip()

        if not key or not code or key in cells:
            raise ValueError(f"Invalid or duplicate cell: {key!r}")

        cells[key] = code

    if not cells:
        raise ValueError("Missing notebook cells")

    return cells


def Samples() -> list[list[float]]:
    """Validate the 75 finite OHLC observations before serializing them."""

    with (SOURCE / "candles.csv").open(encoding="utf-8", newline="") as file:
        rows = csv.reader(file, strict=True)

        if next(rows, []) != ["open", "high", "low", "close"]:
            raise ValueError("Invalid OHLC column order")

        samples = []
        for line, row in enumerate(rows, 2):
            if len(row) != 4:
                raise ValueError(f"Expected four OHLC fields on line {line}")

            try:
                values = [float(value) for value in row]

            except ValueError as error:
                raise ValueError(f"Invalid OHLC number on line {line}") from error

            opening, high, low, close = values
            if not all(map(math.isfinite, values)) or low > min(opening, close) or high < max(opening, close):
                raise ValueError(f"Invalid OHLC candle on line {line}")

            samples.append(values)

    if len(samples) != 75:
        raise ValueError(f"Expected 75 OHLC candles, found {len(samples)}")

    return samples


def Encode(data: bytes) -> str:
    """Encode binary resources for direct inclusion in HTML."""

    return base64.b64encode(data).decode("ascii")


def Styles(assets: Path) -> str:
    """Inline the Fira Code and KaTeX WOFF2 fonts with the lesson styles."""

    brand = (ROOT / "web/brand.css").read_text(encoding="utf-8").split(":root", 1)[0]
    fira = "\n".join(re.findall(r"@font-face\s*\{[^}]+\}", brand))

    for name in ("latin", "cyrillic"):
        data = Encode((assets / f"{name}.woff2").read_bytes())
        fira = fira.replace(f"url('/{name}.woff2')", f"url('data:font/woff2;base64,{data}')")

    with tarfile.open(CACHE / "katex.tgz") as archive:
        css = archive.extractfile("package/dist/katex.min.css")

        if css is None:
            raise ValueError("Missing KaTeX stylesheet")

        katex = css.read().decode("utf-8")

        def InlineFont(match: re.Match[str]) -> str:
            """Read the WOFF2 file from the verified KaTeX archive."""

            font = archive.extractfile(f"package/dist/fonts/{match[1]}")

            if font is None:
                raise ValueError(f"Missing KaTeX font: {match[1]}")

            return f'src:url(data:font/woff2;base64,{Encode(font.read())}) format("woff2")'

        katex = re.sub(
            r'src:url\(fonts/([^/)]+\.woff2)\) format\("woff2"\)(?:,url\(fonts/[^)]+\) format\("[^"]+"\))*',
            InlineFont, katex,
        )

    if "url(fonts/" in katex or fira.count("data:font/woff2;base64,") != 2:
        raise ValueError("Could not inline the local font assets")

    return "\n".join((fira, katex, (SOURCE / "lesson.css").read_text(encoding="utf-8")))


def RuntimeNotice(name: str, version: str, source: str, digest: str) -> str:
    """Read or cache the license from the matching upstream source release."""

    cached = CACHE / f"{name.lower()}-{version}-LICENSE.txt"

    if cached.exists():
        contents = cached.read_bytes()

    else:
        with urllib.request.urlopen(f"https://raw.githubusercontent.com/{source}/LICENSE", timeout=60) as response:
            contents = response.read()

    if hashlib.sha256(contents).hexdigest() != digest:
        raise ValueError(f"Invalid {name} license. Remove {cached} and retry.")

    if not cached.exists():
        with TemporaryDirectory(dir=CACHE) as temp:
            downloaded = Path(temp) / cached.name
            downloaded.write_bytes(contents)
            downloaded.replace(cached)

    project, tag = source.rsplit("/", 1)
    return f"{name} {version}\nSource code: https://github.com/{project}/tree/{tag}\n\n{contents.decode('utf-8')}"


def Notices(assets: Path, notebook: bool) -> str:
    """Include the licenses as text in the page's third-party notices."""

    notices = [
        f"KaTeX\n\n{(assets / 'katex-LICENSE.txt').read_text(encoding='utf-8')}",
        f"Fira Code\n\n{(assets / 'Fira-Code-OFL.txt').read_text(encoding='utf-8')}",
    ]

    if notebook:
        notices.extend(RuntimeNotice(*entry) for entry in RUNTIME_NOTICES)

    return html.escape("\n\n".join(notices))


def BundledRuntime(assets: Path) -> dict[str, str]:
    """Restore the original runtime resources from Academy's transport chunks."""

    parts = json.loads((assets / "runtime.json").read_text(encoding="utf-8"))
    bundled = {}

    for name, files in parts.items():
        data = b"".join((assets / part).read_bytes() for part in files)

        if name.endswith(".wasm"):
            data = gzip.compress(data, compresslevel=6, mtime=0)

        bundled[name] = Encode(data)

    return bundled


def JsonForScript(data: dict) -> str:
    """Serialize data without allowing a literal HTML end tag in the payload."""

    return json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":")).replace("<", r"\u003c")


def Scripts(assets: Path, variant: str) -> str:
    """Place the classic scripts in browser execution order."""

    paths = [assets / "katex.min.js", SOURCE / "plots.js", SOURCE / "common.js"]

    if variant == "notebook":
        paths.append(SOURCE / "kernel.js")

    paths.append(SOURCE / f"{variant}.js")
    scripts = []

    for path in paths:
        script = path.read_text(encoding="utf-8")
        script = re.sub(r"(?m)^[ \t]*//[#@][ \t]*sourceMappingURL=.*$", "", script)

        if re.search(r"</script|<!--", script, re.IGNORECASE):
            raise ValueError(f"Cannot inline script as HTML: {path.name}")

        scripts.append(f"<script>\n{script}\n</script>")

    return "\n".join(scripts)


def Render(template: Path, values: dict[str, str]) -> str:
    """Fill template markers without treating inserted text as a marker."""

    source = template.read_text(encoding="utf-8")
    pattern = r"@@([a-z]+)@@"

    if set(re.findall(pattern, source)) != values.keys():
        raise ValueError(f"Unexpected template markers: {template.name}")

    return re.sub(pattern, lambda match: values[match[1]], source)


def Build() -> list[Path]:
    """Build both documents before replacing any existing output files."""

    csv_text = (SOURCE / "candles.csv").read_bytes().decode("utf-8")
    lesson = JsonForScript({"candles": Samples(), "cells": Cells(), "csv": csv_text})
    DEST.parent.mkdir(parents=True, exist_ok=True)

    with TemporaryDirectory(dir=DEST.parent) as temp:
        assets = Path(temp)
        Runtime(assets)
        Typesetting(assets)
        shared = {
            "styles": Styles(assets),
            "logo": (ROOT / "web/FTech-mark-mini.svg").read_text(encoding="utf-8"),
            "lesson": lesson,
        }
        staged = []

        for variant in ("lab", "notebook"):
            notebook = variant == "notebook"
            values = dict(shared, notices=Notices(assets, notebook), scripts=Scripts(assets, variant))

            if notebook:
                values["runtime"] = JsonForScript(BundledRuntime(assets))

            output = assets / f"Hampel-{variant.title()}.html"
            output.write_text(Render(SOURCE / f"{variant}.html", values), encoding="utf-8", newline="\n")
            staged.append(output)

        DEST.mkdir(exist_ok=True)
        return [path.replace(DEST / path.name) for path in staged]


if __name__ == "__main__":
    for path in Build():
        print(path.relative_to(ROOT))
