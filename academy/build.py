"""Publish a fresh allowlist, never a copy of the author tree."""

import argparse
import ast
import hashlib
import html
import json
import re
import shutil
import subprocess
import tarfile
import tempfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "build"
WEB = ("index.html", "app.js", "style.css", "runner.html", "coast.svg")
ARCHIVE = "https://registry.npmjs.org/pyodide/-/pyodide-0.27.7.tgz"
DIGEST = "89d5d952675eb08e11286e52c7238f1248ce71726e896db9703e73bef23dc343"
PART = 1_400_000


def Runtime(public):
    """Pin upstream bytes and stay below the gateway response limit."""

    cache = ROOT / ".cache/pyodide.tgz"
    cache.parent.mkdir(exist_ok=True)

    if not cache.exists():
        with urllib.request.urlopen(ARCHIVE, timeout=90) as response:
            cache.write_bytes(response.read())

    if hashlib.sha256(cache.read_bytes()).hexdigest() != DIGEST:
        raise ValueError("Invalid Pyodide archive. Remove .cache/pyodide.tgz and retry.")

    parts: dict[str, list[str]] = {}

    with tarfile.open(cache) as tar:
        for name in ("pyodide.js", "pyodide.asm.js", "pyodide.asm.wasm", "pyodide-lock.json", "python_stdlib.zip"):
            stream = tar.extractfile("package/" + name)

            if stream is None:
                raise ValueError("Missing runtime file")

            data = stream.read()
            parts[name] = []

            for pos in range(0, len(data), PART):
                file = f"py-{name}-{pos}.bin"
                (public / file).write_bytes(data[pos:pos + PART])
                parts[name].append(file)

    Write(public / "runtime.json", parts)


def Write(path, value):
    """Keep the internal and delivery formats independent."""

    path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")


def Read(path):
    """Read course source as UTF-8 on every platform."""

    return json.loads(path.read_text(encoding="utf-8"))


def Select(record, names):
    """Reject unreviewed fields, including answers attached to a step."""

    if set(record) != set(names.split()):
        raise ValueError(f"Expected only {names}")

    return record


def CheckId(value):
    """Validate path components before using them in output names."""

    if not re.fullmatch("[a-z][a-z0-9-]{0,39}", value):
        raise ValueError("Invalid ID")

    return value


def Student(notebook, lang):
    """Reconstruct cells by stable ID, dropping attachments, outputs and metadata."""

    cells = {cell["id"]: cell for cell in notebook["cells"]}

    if len(cells) != len(notebook["cells"]):
        raise ValueError("Ambiguous cell ID")

    clean = []

    for key in (lang, "data", "edit"):
        kind = "markdown" if key == lang else "code"
        source = "".join(cells[key]["source"])

        if cells[key]["cell_type"] != kind or not source.strip() or "{{" in source:
            raise ValueError("Invalid student cell")

        cell: dict = dict(id=key, cell_type=kind, source=source, metadata={})

        if kind == "code":
            cell.update(outputs=[], execution_count=None)

        clean.append(cell)

    kernel = dict(name="python3", display_name="Python 3", language="python")

    return dict(nbformat=4, nbformat_minor=5, cells=clean, metadata=dict(kernelspec=kernel))


def Render(book, quarto):
    """Use Quarto's notebook reader without executing code or shipping scripts."""

    if quarto:
        result = subprocess.run(
            ["quarto", "pandoc", "-f", "ipynb", "-t", "html", "--no-highlight", "--wrap=none"],
            input=json.dumps(book).encode(), check=True, capture_output=True,
        )
        output = result.stdout.decode()

        for tag in re.findall(r"<[^>]*>", output):
            if not re.fullmatch(r'</?(?:p|em|strong|code|div|pre)>|<pre class="python">|<div id="(?:en|ru|data|edit)" class="cell (?:code|markdown)">', tag):
                raise ValueError("Unsafe or unsupported notebook markup")

        return output

    intro, data, edit = [html.escape(cell["source"]) for cell in book["cells"]]

    return f"<p>{intro}</p><pre><code>{data}</code></pre><pre><code>{edit}</code></pre>"


def Chart(values):
    """Render a private data illustration only from bounded numeric observations."""

    if not 1 <= len(values) <= 16 or not all(type(v) is int and 0 <= v <= 1000 for v in values):
        raise ValueError("Invalid chart values")

    bars = ""

    for i, value in enumerate(values):
        x = i * 70
        height = 66 * value / max(1, max(values))
        bars += f'<rect x="{x + 9}" y="{100-height}" width="52" height="{height}" rx="5" fill="#087568"/>'
        bars += f'<text x="{x+35}" y="{93-height}" text-anchor="middle" font-family="sans-serif">{value}</text>'

    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {70*len(values)} 108">{bars}</svg>'


def BuildCourse(folder, target, quarto):
    """Split public metadata, authenticated files and server-only keys."""

    course = Select(Read(folder / "course.json"), "id price label title intro steps")
    slug = CheckId(course["id"])
    dest = target / "paid" / slug
    dest.mkdir(parents=True)
    keys: dict[str, dict] = {}
    seen = set()

    if not re.fullmatch(r"[1-9]\d{0,5}\.\d\d", course["price"]):
        raise ValueError("Invalid price")

    for step in course["steps"]:
        key = CheckId(step["id"])
        kind = step["kind"]

        if key in seen or kind not in ("lesson", "lab", "exam"):
            raise ValueError("Duplicate ID or unknown step")

        seen.add(key)
        base = "id kind title minutes"

        if kind == "lesson":
            Select(step, base + " text samples formula quiz")
            Select(step["quiz"], "id options correct question hint why")
            CheckId(step["quiz"]["id"])

            if step["quiz"]["correct"] not in step["quiz"]["options"]:
                raise ValueError("Invalid quiz")

            for field in ("hint", "why", "question"):
                Select(step["quiz"][field], "en ru")

            Select(step["text"], "en ru")
            continue

        Select(step, base)
        spec = Read(folder / f"{key}.json")

        if kind == "exam":
            Select(spec, "threshold questions")
            keys[key] = {}

            for question in spec["questions"]:
                qid = CheckId(question["id"])

                if qid in keys[key] or question["review"] not in seen - {key}:
                    raise ValueError("Invalid question")

                if question["kind"] not in ("choice", "number"):
                    raise ValueError("Unsupported question")

                Select(question["text"], "en ru")

                for option in question.get("options", {}).values():
                    Select(option, "en ru")

                keys[key][qid] = [question.pop("answer"), question.pop("review")]
                Select(question, "id kind text options" if question["kind"] == "choice" else "id kind text")

            if not 1 <= spec["threshold"] <= len(keys[key]):
                raise ValueError("Invalid pass threshold")

        else:
            Select(spec, "examples hint")
            Select(spec["hint"], "en ru")
            notebook = Read(folder / f"{key}.ipynb")
            data = Student(notebook, "en")["cells"][1]["source"]
            spec["samples"] = ast.literal_eval(data.splitlines()[0].removeprefix("flashes = "))

            for index, example in enumerate(spec["examples"]):
                Select(example, "samples expected" if index else "expected")

            (dest / f"{key}.svg").write_text(Chart(spec["samples"]), encoding="utf-8")

            for lang in ("en", "ru"):
                book = Student(notebook, lang)
                Write(dest / f"{key}-{lang}.ipynb", book)
                rendered = Render(book, quarto)
                (dest / f"{key}-{lang}.html").write_text(rendered, encoding="utf-8")

        Write(dest / f"{key}.json", spec)

    for step in course["steps"]:
        for field in [step["title"], course["title"], course["intro"], course["label"]]:
            Select(field, "en ru")

    return course, keys


def Build(source=ROOT / "courses", dist=DIST, quarto=False, runtime=True):
    """Stage outputs before replacing the previous known artifact set."""

    with tempfile.TemporaryDirectory(dir=dist.parent) as temp:
        target = Path(temp)
        public = target / "public"
        public.mkdir()
        catalog, exams = [], {}

        for file in WEB:
            shutil.copyfile(ROOT / "web" / file, public / file)

        for file in sorted(source.glob("*/course.json")):
            course, keys = BuildCourse(file.parent, target, quarto)
            catalog.append(course)
            exams[course["id"]] = keys

        if not catalog:
            raise ValueError("Missing course")

        Write(public / "catalog.json", catalog)
        Write(target / "server.json", {"courses": catalog, "exams": exams})

        if runtime:
            Runtime(public)

        if dist.exists():
            shutil.rmtree(dist)

        target.rename(dist)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--quarto", action="store_true")
    Build(quarto=parser.parse_args().quarto)
