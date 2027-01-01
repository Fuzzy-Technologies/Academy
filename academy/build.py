"""Publish a fresh allowlist, never a copy of the author tree."""

import argparse
import hashlib
import html
import json
import keyword
import math
import re
import shutil
import subprocess
import tarfile
import tempfile
import urllib.request
from pathlib import Path

from .identity import (
    CheckId,
    CheckManifest,
    CheckRoutes,
    CheckUpgrade,
    IsOpen,
    LegacyRequirements,
    Normalize,
    OpenExams,
    UniqueFields,
)
from .information import Information

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "build"
WEB = (
    "favicon.ico", "shell.js", "shop.js", "lessons.js", "progress.js", "Fuzzy-Technologies-Academy.webp",
    "index.html", "app.js", "style.css", "runner.html", "brand.css", "effects.js",
    "team.webp", "FTech-mark-mini.svg", "FuzzyTechnologies-Logo-registered.svg",
)
CORE_COVERS = ("coast", "history", "algebra", "data", "trading")
COVERS = (*CORE_COVERS, "lumen")
FONT = "https://registry.npmjs.org/@fontsource-variable/fira-code/-/fira-code-5.2.7.tgz"
ARCHIVE = "https://registry.npmjs.org/pyodide/-/pyodide-0.27.7.tgz"
DIGEST = "89d5d952675eb08e11286e52c7238f1248ce71726e896db9703e73bef23dc343"
PART = 1_400_000


def Typesetting(public):
    """Serve pinned, offline Markdown and TeX engines without running package scripts."""

    cache = ROOT / ".cache"
    cache.mkdir(exist_ok=True)

    for name, version, digest in (
        ("markdown-it", "14.1.1", "26ae94d662cc6ccfde9a36660e281fed0e363470ff7e532127a313d7a4437f15"),
        ("katex", "0.16.22", "e9e0d167db3175481cbadaff38e8d90b130f6a3ddb451a47e43c577fd511f365"),
    ):
        archive = cache / f"{name}.tgz"

        if not archive.exists():
            url = f"https://registry.npmjs.org/{name}/-/{name}-{version}.tgz"

            with urllib.request.urlopen(url, timeout=60) as response:
                archive.write_bytes(response.read())

        if hashlib.sha256(archive.read_bytes()).hexdigest() != digest:
            raise ValueError(f"Invalid {name} archive")

        with tarfile.open(archive) as tar:
            assets = [("LICENSE", name + "-LICENSE.txt"), (f"dist/{name}.min.js", name + ".min.js")]

            if name == "katex":
                assets.append(("dist/fonts/KaTeX_Main-Regular.woff2", "math.woff2"))

            for src, dst in assets:
                part = tar.extractfile("package/" + src)

                if part is None:
                    raise ValueError("Missing typesetting asset")

                (public / dst).write_bytes(part.read())


def Runtime(public):
    """Pin upstream bytes and stay below the gateway response limit."""

    cache = ROOT / ".cache/pyodide.tgz"
    cache.parent.mkdir(exist_ok=True)

    if not cache.exists():
        with urllib.request.urlopen(ARCHIVE, timeout=90) as response:
            cache.write_bytes(response.read())

    if hashlib.sha256(cache.read_bytes()).hexdigest() != DIGEST:
        raise ValueError("Invalid Pyodide archive. Remove .cache/pyodide.tgz and retry.")

    font = cache.with_name("fira-code.tgz")

    if not font.exists():
        with urllib.request.urlopen(FONT, timeout=90) as response:
            font.write_bytes(response.read())

    fingerprint = "ac69375d1763089a6d224e0ce6aaba66bdb5a0ca26fc887e666599ec9c914a88"

    if hashlib.sha256(font.read_bytes()).hexdigest() != fingerprint:
        raise ValueError("Invalid Fira Code archive. Remove .cache/fira-code.tgz and retry.")

    with tarfile.open(font) as tar:
        for name in ("latin", "cyrillic", "LICENSE"):
            path = "LICENSE" if name == "LICENSE" else f"files/fira-code-{name}-wght-normal.woff2"
            component = tar.extractfile("package/" + path)

            if component is None:
                raise ValueError("Missing font component")

            dest = "Fira-Code-OFL.txt" if name == "LICENSE" else name + ".woff2"
            (public / dest).write_bytes(component.read())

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

    if names == "en ru" and not all(isinstance(value, str) and value.strip() for value in record.values()):
        raise ValueError("Both translations must be plain strings")

    return record


def Student(notebook, lang):
    """Reconstruct cells by stable ID, dropping attachments, outputs and metadata."""

    cells = {cell["id"]: cell for cell in notebook["cells"]}

    if len(cells) != len(notebook["cells"]):
        raise ValueError("Ambiguous cell ID")

    clean = []

    setup = [key for key in cells if re.fullmatch(r"data(?:-[a-z0-9-]+)?", key)]

    if len(setup) > 16 or lang not in cells or "edit" not in cells:
        raise ValueError("Invalid student notebook layout")

    for key in (lang, *setup, "edit"):
        kind = "markdown" if key == lang else "code"
        source = "".join(cells[key]["source"])

        if cells[key]["cell_type"] != kind or not source.strip() or (kind == "code" and "{{" in source):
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
            if not re.fullmatch(r'</?(?:p|em|strong|code|div|pre)>|<pre class="python">|<div id="(?:en|ru|data(?:-[a-z0-9-]+)?|edit)" class="cell (?:code|markdown)">', tag):
                raise ValueError("Unsafe or unsupported notebook markup")

        return output

    intro, *code = [html.escape(cell["source"]) for cell in book["cells"]]

    return f"<p>{intro}</p>" + "".join(f"<pre><code>{source}</code></pre>" for source in code)


def Chart(values, pulses=False):
    """Render diagrams from the same observations that students see in their lesson."""

    if not 1 <= len(values) <= 16 or not all(type(v) is int and 0 <= v <= 1000 for v in values):
        raise ValueError("Invalid chart values")

    parts = ['<svg xmlns="http://www.w3.org/2000/svg" width="1000" height="210" viewBox="0 0 1000 210">',
             '<rect width="1000" height="210" fill="#0b131e"/>',
             '<path stroke="#55e7ff" opacity=".14" d="M0 48H1000M0 96H1000M0 144H1000"/>']
    width = 1000 / len(values)

    for index, value in enumerate(values):
        x = width * (index + 0.5)

        if index:
            parts.append(f'<path d="M{x-width/2} 20v170" stroke="#55e7ff" opacity=".3" stroke-dasharray="4 5"/>')

        if pulses:
            unit = width * .74 / max(values + [1])
            path = f"M{x-width*.41} 130H{x-unit*value/2}"

            for _ in range(value):
                path += f"h{unit*.25}v-80h{unit*.5}v80h{unit*.25}"

            parts.append(f'<path d="{path}H{x+width*.41}" fill="none" stroke="#55e7ff" stroke-width="4"/>')

        else:
            height = 115 * value / max(1, max(values))
            parts.append(f'<rect x="{x-width*.23}" y="{146-height}" width="{width*.46}" height="{height}" '
                         'rx="5" fill="#55e7ff" opacity=".85"/>')

        parts.append(f'<text x="{x}" y="190" font-family="monospace" font-size="32" fill="#5dff8d" '
                     f'text-anchor="middle">{value}</text>')

    return "".join(parts) + "</svg>"


def Timeline(samples: dict) -> str:
    """Plot exact instants on one linear scale with alternating windows."""

    if samples.keys() != {"seconds", "window", "records"}:
        raise ValueError("Invalid timeline pulse counts")

    end, width, records = (samples["seconds"], samples["window"], samples["records"])

    if (type(end) is not int or end not in (10, 20) or type(width) not in (int, float)
            or width not in (2.5, 5, 10) or not isinstance(records, dict) or not 1 <= len(records) <= 2):
        raise ValueError("Invalid timeline scale")

    count = int(end / width)
    bottom = 16 + 46 * len(records)
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="600" height="{bottom+37}" '
             f'viewBox="0 0 600 {bottom+37}"><rect width="100%" height="100%" fill="#091930"/>',
             '<g font-family="monospace" font-size="25" text-anchor="middle" fill="#dbedff">']

    for i in range(count):
        color = "#142c47" if i % 2 == 0 else "#10233e"
        parts.append(f'<rect x="{54+520*i/count}" y="12" width="{520/count}" height="{bottom-10}" fill="{color}"/>')

    for i in range(21):
        x = 54 + 26 * i
        tick = i % 5 == 0
        parts.append(f'<path d="M{x} {12 if tick else bottom-4}V{bottom+3}" stroke="#6081a2"/>')

        if tick:
            label = f"{end*i/20:g}".replace(".5", "½")
            parts.append(f'<text x="{x}" y="{bottom+27}">{label}</text>')

    for row, (label, times) in enumerate(records.items()):
        if (not re.fullmatch("[A-Z]", label) or not isinstance(times, list) or len(times) > 12
                or any(type(t) not in (int, float) or not 0 <= t < end for t in times)
                or times != sorted(set(times))):
            raise ValueError("Invalid flash times")

        y = 35 + row * 46
        parts.append(f'<text x="24" y="{y+8}" font-weight="bold">{label}</text>'
                     f'<path d="M54 {y}H574" stroke="#61ccc8" stroke-width="2"/>')

        for instant in times:
            x = 54 + 520 * instant / end
            parts.append(f'<circle cx="{x}" cy="{y}" r="16" fill="#ffa844" opacity=".19"/>'
                         f'<path d="M{x} {y-16}v32" stroke="#ffcd75" stroke-width="3"/>'
                         f'<circle cx="{x}" cy="{y}" r="7" fill="#ffdf87" stroke="#fff9cd" stroke-width="2"/>')

    return "".join(parts) + "</g></svg>"


def CheckCard(item):
    """Keep the cover local and require both translations on every card."""

    CheckId(item["id"])

    if item["cover"] not in COVERS:
        raise ValueError("Unknown catalog cover")

    for field in ("title", "intro", "topic"):
        Select(item[field], "en ru")


def Upcoming(items, products):
    """Validate public announcements separately from lessons and sellable products."""

    ids = set()

    for item in items:
        Select(item, "id cover free related journal title topic intro description topics")
        CheckCard(item)
        Select(item["description"], "en ru")

        if item["id"] in ids or item["id"] in products:
            raise ValueError("Duplicate announcement or product")

        ids.add(item["id"])

        if any(type(item[key]) is not bool for key in ("free", "journal")):
            raise ValueError("Expected announcement flags")

        if not isinstance(item["topics"], list) or not item["topics"]:
            raise ValueError("Expected a course outline")

        for topic in item["topics"]:
            Select(topic, "en ru")

    for item in items:
        related = item["related"]

        if related is not None and (related == item["id"] or related not in ids):
            raise ValueError("Invalid related announcement")

    return items


def BuildCourse(folder, target, quarto, *, rehearsal=False):
    """Split public metadata, authenticated files and server-only keys."""

    if rehearsal:
        from .illustrations import Illustrations
        from .rehearsal import Lecture, Periods, PrivateJson

        course = PrivateJson(folder / "course.json")
        Periods(course)

    else:
        course = Read(folder / "course.json")
    course.setdefault("completion", "all")
    course.setdefault("navigation", "sequential")
    course.setdefault("listed", True)
    course.setdefault("topic", {"en": "Practice", "ru": "Практика"})
    course.setdefault("cover", "coast")
    Normalize(course)
    fields = "id access price label title intro steps completion listed topic cover modules aliases"
    fields += " content_version assessment_version conditions navigation"

    if rehearsal:
        fields += " period_titles"

    if "open_modules" in course:
        fields += " open_modules"

    if "overview" in course:
        Select(course["overview"], "en ru")
        fields += " overview"

    Select(course, fields)
    CheckCard(course)
    conditions = course["conditions"]

    if not isinstance(conditions, dict):
        raise ValueError("Missing course conditions")

    Select(conditions, "goal audience prerequisites document")

    for field in ("goal", "audience", "prerequisites"):
        if not isinstance(conditions[field], dict):
            raise ValueError("Expected bilingual course conditions")

        Select(conditions[field], "en ru")

    if conditions["document"] != "none":
        raise ValueError("Document issuance is unavailable for published courses")

    if type(course["listed"]) is not bool:
        raise ValueError("Expected a catalog visibility flag")

    if course["completion"] not in ("all", "exam"):
        raise ValueError("Invalid completion policy")

    if course["completion"] == "exam" and sum(step["kind"] == "exam" for step in course["steps"]) != 1:
        raise ValueError("Exam completion requires exactly one exam")

    slug = course["id"]
    access = course["access"]
    free = access == "free"
    private = target / "paid" / slug
    public = target / "public/materials" / slug

    if private.exists() or public.exists():
        raise ValueError("Duplicate product ID")

    (public if free else private).mkdir(parents=True)

    if rehearsal:
        figures = Illustrations(folder, slug, private)

    rules: dict[str, tuple] = {}
    keys: dict[str, dict] = {}
    seen = set()
    questions = set()

    if access not in ("free", "demo", "paid") or not re.fullmatch(
            r"0\.00" if free else r"[1-9][0-9]{0,5}\.[0-9]{2}", course["price"]):
        raise ValueError("Access and price must agree")

    if not course["steps"] or course["steps"][0]["kind"] != "lesson":
        raise ValueError("The introduction must be free")

    Select(course["label"], "en ru")

    for step in course["steps"]:
        Select(step["title"], "en ru")

        if type(step["minutes"]) is not int or step["minutes"] < 1:
            raise ValueError("Expected a positive duration")

        key = CheckId(step["id"])
        kind = step["kind"]

        if key in seen or kind not in ("lesson", "lab", "exam"):
            raise ValueError("Duplicate ID or unknown step")

        seen.add(key)
        base = "id kind title minutes module aliases"

        if rehearsal:
            base += " period"

        opened = IsOpen(course, step)
        dest = public if opened else private

        if "summary" in step:
            Select(step["summary"], "en ru")
            base += " summary"

        if rehearsal and kind == "exam":
            base += " scope"

        if kind == "lesson" and not rehearsal:
            step.setdefault("samples", None)
            step.setdefault("formula", "")
            Select(step, base + " text samples formula quiz")
            quiz = step["quiz"]
            optional = "".join(f" {field}" for field in ("labels", "feedback") if field in quiz)
            Select(quiz, "id options correct question hint why" + optional)
            quiz_id = CheckId(step["quiz"]["id"])

            if quiz_id in questions:
                raise ValueError("Duplicate quiz ID")

            questions.add(quiz_id)
            rules[key] = (quiz_id, step["quiz"]["correct"], step["quiz"]["options"])

            samples = step["samples"]

            if not isinstance(step["formula"], str):
                raise ValueError("Expected a plain formula")

            if isinstance(samples, dict):
                diagram = Timeline(samples)
                rules[key] += (samples,)

            elif samples is not None and (not isinstance(samples, list) or not 1 <= len(samples) <= 8
                                        or not all(type(v) is int and 0 <= v <= 12 for v in samples)):
                raise ValueError("Expected small pulse counts")

            if (not all(isinstance(v, str) for v in step["quiz"]["options"])
                    or step["quiz"]["correct"] not in step["quiz"]["options"]):
                raise ValueError("Invalid quiz")

            if "labels" in quiz:
                labels = quiz["labels"]

                if (not isinstance(labels, dict) or set(labels) != set(quiz["options"])
                        or len(labels) != len(quiz["options"])):
                    raise ValueError("Expected one label per option")

                for label in labels.values():
                    if not isinstance(label, dict):
                        raise ValueError("Invalid option label")

                    Select(label, "en ru")

                for lang in ("en", "ru"):
                    if len({label[lang].strip() for label in labels.values()}) != len(labels):
                        raise ValueError("Duplicate option label")

            if "feedback" in quiz:
                feedback = quiz["feedback"]
                wrong = set(quiz["options"]) - {quiz["correct"]}

                if (not isinstance(feedback, dict) or set(feedback) != wrong
                        or len(wrong) + 1 != len(quiz["options"])):
                    raise ValueError("Expected feedback for each incorrect option only")

                for message in feedback.values():
                    if not isinstance(message, dict):
                        raise ValueError("Invalid option feedback")

                    Select(message, "en ru")

                for lang in ("en", "ru"):
                    if len({message[lang].strip() for message in feedback.values()}) != len(wrong):
                        raise ValueError("Duplicate option feedback")

            for field in ("hint", "why", "question"):
                Select(step["quiz"][field], "en ru")

            if step["text"] == "markdown":
                step["text"] = {
                    lang: (folder / f"{key}-{lang}.md").read_text(encoding="utf-8") for lang in ("en", "ru")
                }

            Select(step["text"], "en ru")

            if not opened:
                Write(dest / f"{key}.json", {k: step.pop(k) for k in ("text", "samples", "formula", "quiz")})
                step["has_chart"] = samples is not None
                chart = dest / f"{key}.svg"

            else:
                chart = target / "public" / f"pulse-{slug}-{key}.svg"

            if samples is not None:
                chart.write_text(diagram if isinstance(samples, dict) else Chart(samples, pulses=True), encoding="utf-8")

            continue

        dest.mkdir(parents=True, exist_ok=True)

        if rehearsal and kind == "lesson":
            pages, spec = Lecture(folder, step, figures)
            step.update(lecture=True, page_count=len(pages), has_chart=False)
            base += " lecture page_count has_chart"

        else:
            spec = (PrivateJson if rehearsal else Read)(folder / f"{key}.json")

        Select(step, base)

        if kind in ("exam", "lesson"):
            if "timeline" in spec:
                Select(spec, "threshold questions timeline")

                if not isinstance(spec["timeline"], dict):
                    raise ValueError("Invalid timeline")

                spec["diagram"] = Timeline(spec["timeline"])

            else:
                Select(spec, "threshold questions")

            keys[key] = {}
            grading: dict[str, tuple] = {}
            rules[key] = (spec["threshold"], grading, spec["timeline"]) if "timeline" in spec else (spec["threshold"], grading)

            for question in spec["questions"]:
                qid = CheckId(question["id"])

                reviews = {key} if kind == "lesson" else seen - {key}

                if qid in questions or question["review"] not in reviews:
                    raise ValueError("Invalid question")

                questions.add(qid)

                if question["kind"] not in ("choice", "number"):
                    raise ValueError("Unsupported question")

                Select(question["text"], "en ru")

                if question["kind"] == "choice":
                    if question["answer"] not in question["options"] or len(question["options"]) < 2:
                        raise ValueError("Unreachable choice answer")

                    for option, label in question["options"].items():
                        CheckId(option)
                        Select(label, "en ru")

                elif not re.fullmatch(r"-?[0-9]{1,12}([.][0-9]{1,8})?", question["answer"]):
                    raise ValueError("Unreachable numeric answer")

                grading[qid] = (question["kind"], sorted(question.get("options", {})))
                keys[key][qid] = [question.pop("answer"), question.pop("review")]
                Select(question, "id kind text options" if question["kind"] == "choice" else "id kind text")

            if type(spec["threshold"]) is not int or not 1 <= spec["threshold"] <= len(keys[key]):
                raise ValueError("Invalid pass threshold")

            if "overview" in course:
                step["pass_mark"] = {"required": spec["threshold"], "total": len(keys[key])}

            if kind == "lesson":
                spec["pages"] = pages

        else:
            spec.setdefault("display", None)
            Select(spec, "examples hint function display")
            Select(spec["hint"], "en ru")
            notebook = Read(folder / f"{key}.ipynb")
            entry = spec["function"]
            rules[key] = (entry, spec["examples"])

            if (not re.fullmatch(r"[a-zA-Z][a-zA-Z_0-9]{0,63}", entry) or keyword.iskeyword(entry)
                    or not 1 <= len(spec["examples"]) <= 32):
                raise ValueError("Invalid callable or public check count")

            for example in spec["examples"]:
                Select(example, "samples expected")
                values = example["samples"]

                if (not isinstance(values, list) or len(values) > 256 or
                        not all(type(v) in (float, int) and math.isfinite(v)
                                for v in [*values, example["expected"]])):
                    raise ValueError("Invalid public numeric check")

            step["has_chart"] = spec["display"] is not None

            if spec["display"] is not None:
                Select(spec["display"], "en ru")
                (dest / f"{key}.svg").write_text(Chart(spec["examples"][0]["samples"]), encoding="utf-8")

            for lang in ("en", "ru"):
                book = Student(notebook, lang)
                Write(dest / f"{key}-{lang}.ipynb", book)
                rendered = Render(book, quarto)
                (dest / f"{key}-{lang}.html").write_text(rendered, encoding="utf-8")

        Write(dest / f"{key}.json", spec)

    if rehearsal:
        figures.Finish()

    course["legacy_required"] = LegacyRequirements(course)
    digest = hashlib.sha256(json.dumps(rules, sort_keys=True).encode()).hexdigest()

    return course, keys, digest


def Build(source=ROOT / "courses", dist=DIST, quarto=False, runtime=True, provider_path=None, previous=None,
          *, rehearsal=False):
    """Stage outputs before replacing the previous known artifact set."""

    if rehearsal and (dist.resolve().is_relative_to(ROOT) or dist.exists() or previous or provider_path or quarto):
        raise ValueError("A private rehearsal needs a fresh external destination")

    baselines = []
    current = dist / "server.json"

    if not current.exists() and (dist / "public/catalog.json").exists():
        raise ValueError("Missing current server manifest")

    for path in (current if current.exists() else None, previous):
        if path is not None:
            baseline = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=UniqueFields)
            CheckManifest(baseline, baseline=True)
            baselines.append(baseline)

    with tempfile.TemporaryDirectory(dir=dist.parent) as temp:
        target = Path(temp)
        public = target / "public"
        public.mkdir()
        (target / "paid").mkdir()
        catalog, exams, digests = [], {}, {}

        Typesetting(public)

        for file in WEB:
            shutil.copyfile(ROOT / "web" / file, public / file)

        if not rehearsal:
            from .shop import Load

            shop, _ = Load(public)
            Write(public / "shop.json", shop)

        Information(public, provider_path=provider_path)

        for cover in COVERS:
            shutil.copyfile(ROOT / "web" / f"{cover}.svg", public / f"{cover}.svg")

        for file in sorted(source.glob("*/course.json")):
            course, keys, digest = BuildCourse(file.parent, target, quarto, rehearsal=rehearsal)

            if course["id"] in exams:
                raise ValueError("Duplicate product across access tiers")

            catalog.append(course)
            exams[course["id"]] = keys
            digests[course["id"]] = digest

        if not catalog:
            raise ValueError("Missing course")

        routes = CheckRoutes(catalog)
        Write(public / "upcoming.json", [] if rehearsal else Upcoming(Read(ROOT / "web/upcoming.json"), routes))
        opened = OpenExams(catalog)

        if rehearsal:
            for course in catalog:
                for step in course["steps"]:
                    if step.get("lecture") and IsOpen(course, step):
                        opened.setdefault(course["id"], set()).add(step["id"])

        open_exams = {
            slug: {key: Read(public / "materials" / slug / f"{key}.json") for key in sorted(keys)}
            for slug, keys in opened.items()
        }
        config = {"courses": catalog, "exams": exams, "open_exams": open_exams, "assessment_digests": digests}

        for baseline in baselines:
            CheckUpgrade(baseline, config)

        Write(public / "catalog.json", catalog)
        Write(target / "server.json", config)

        if runtime:
            Runtime(public)

        previous = target.with_name(target.name + ".previous")
        replacing = dist.exists()

        if replacing:
            dist.rename(previous)

        try:
            target.rename(dist)

        except OSError:
            if replacing:
                previous.rename(dist)

            raise

        if replacing:
            shutil.rmtree(previous)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--quarto", action="store_true")
    parser.add_argument("--provider", type=Path)
    parser.add_argument("--previous", type=Path, help="Trusted previous private server.json for clean builds")
    args = parser.parse_args()
    Build(quarto=args.quarto, provider_path=args.provider, previous=args.previous)
