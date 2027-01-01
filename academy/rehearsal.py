"""Private, temporary author sessions on the standard Academy builder and API."""

import json
import secrets
from contextlib import contextmanager
from http.cookies import CookieError, SimpleCookie
from pathlib import Path
from tempfile import TemporaryDirectory

from .build import ROOT, Build, Select
from .identity import CheckId, UniqueFields
from .serve import CSP, Create, Handler
from .store import SQLite


def Plain(path: Path) -> Path:
    """Reject links and Windows junctions before following a source path."""

    if path.is_symlink() or path.is_junction():
        raise ValueError("Linked course sources are not supported")

    return path


def PrivateJson(path: Path) -> dict:
    """Read an unambiguous JSON object from the selected directory only."""

    Plain(path.parent)
    data = json.loads(Plain(path).read_text(encoding="utf-8"), object_pairs_hook=UniqueFields)

    if not isinstance(data, dict):
        raise ValueError("Expected a JSON object")

    return data


def Periods(course: dict) -> None:
    """Validate the lecture sequence and name the existing server-graded assessments."""

    modules = course.get("modules", ["main"])
    steps = course["steps"]

    if course["access"] not in ("paid", "free"):
        raise ValueError("Use the existing static demo for the synthetic pilot")

    if course["access"] == "paid" and course.get("open_modules") != modules[:1]:
        raise ValueError("A paid rehearsal requires an explicit open first period")

    if course.get("navigation", "sequential") != "sequential":
        raise ValueError("Use sequential navigation for lecture rehearsals")

    course.setdefault("overview", course["intro"])
    titles = course.setdefault("period_titles", {
        key: {"en": f"Period {i}", "ru": f"Период {i}"} for i, key in enumerate(modules, 1)
    })

    if set(titles) != set(modules) or course.get("completion", "all") != "all":
        raise ValueError("Expected all periods and all required steps")

    for label in titles.values():
        Select(label, "en ru")

    paged = any("pages" in step for step in steps)
    periods: list[str] = []
    tested: set[str] = set()

    for step in steps:
        module = CheckId(step.get("module", "main"))

        if step["kind"] == "lesson":
            if module in tested:
                raise ValueError("A lecture cannot follow its period test")

            if not periods or periods[-1] != module:
                periods.append(module)

            continue

        if step["kind"] != "exam" or not periods or module != periods[-1]:
            raise ValueError("Expected a lecture or assessment in the current period")

        scope = step.setdefault("scope", "final" if step is steps[-1] else "period")

        if scope == "period" and module not in tested:
            tested.add(module)

        elif scope != "final" or step is not steps[-1]:
            raise ValueError("Expected a single period test and a last final")

    if paged and (periods != modules or tested != set(modules) or steps[-1].get("scope") != "final"):
        raise ValueError("Paged courses require one test per period and a final")


def Quiz(quiz: dict, key: str) -> dict:
    """Adapt an existing practice choice to the server grader without publishing feedback keys."""

    extra = "".join(f" {field}" for field in ("labels", "feedback") if field in quiz)
    Select(quiz, "id options correct question hint why" + extra)
    options = quiz["options"]

    if (not isinstance(options, list) or not all(isinstance(value, str) for value in options)
            or len(set(options)) != len(options) or quiz["correct"] not in options):
        raise ValueError("Invalid lecture quiz")

    labels = quiz.get("labels", {value: dict(en=value, ru=value) for value in options})

    if set(labels) != set(options):
        raise ValueError("Missing choice labels")

    choices = {f"option-{i}": labels[value] for i, value in enumerate(options)}
    return {"threshold": 1, "questions": [{
        "id": quiz["id"], "kind": "choice", "text": quiz["question"], "options": choices,
        "answer": f"option-{options.index(quiz['correct'])}", "review": key,
    }]}


def Draft(folder: Path, module: str, item: str) -> dict[str, str]:
    """Read only the named bilingual manuscript in a sibling editorial tree."""

    if folder.parent.name != "preview":
        raise ValueError("Draft references require a preview manifest")

    path = folder.parent.parent

    for part in ("courses", CheckId(folder.name), "modules", CheckId(module), "lessons", item):
        path = Plain(path / part)

    return {lang: Plain(path / f"{lang}.md").read_text(encoding="utf-8") for lang in ("en", "ru")}


def Lecture(folder: Path, step: dict) -> tuple[list[dict], dict]:
    """Collect bilingual pages and a single end-of-lecture assessment."""

    key = step["id"]
    pages = step.pop("pages", None)

    if pages is None:
        pages = [dict(id=key, title=step["title"], text=step.pop("text"))]

    if not isinstance(pages, list) or not pages:
        raise ValueError("Expected at least one lecture page")

    seen: set[str] = set()

    for page in pages:
        Select(page, "id title text")
        item = CheckId(page["id"])

        if item in seen:
            raise ValueError("Duplicate page ID")

        seen.add(item)
        Select(page["title"], "en ru")

        if page["text"] == "markdown":
            page["text"] = {
                lang: Plain(folder / f"{item}-{lang}.md").read_text(encoding="utf-8") for lang in ("en", "ru")
            }

        elif page["text"] == "draft":
            page["text"] = Draft(folder, step["module"], item)

        Select(page["text"], "en ru")

    formula = step.pop("formula", "")

    if step.pop("samples", None) is not None or not isinstance(formula, str):
        raise ValueError("Use Markdown and math in private lecture pages")

    if formula:
        for lang in ("ru", "en"):
            pages[-1]["text"][lang] += f"\n\n$${formula}$$"

    spec = Quiz(step.pop("quiz"), key) if "quiz" in step else PrivateJson(folder / f"{key}.json")
    return pages, spec


class PrivateHandler(Handler):
    """Require a per-run local invitation before serving even the open period."""

    csp = CSP.replace("form-action https://auth.robokassa.ru", "form-action 'none'")

    def Admit(self):
        """Exchange the temporary start link for an HTTP-only browser session."""

        ticket = self.server.ticket
        host = self.server.origin.removeprefix("http://")
        name = self.server.cookie_name

        if self.headers.get_all("Host") != [host] or self.headers.get("Sec-Fetch-Site") == "cross-site":
            self.send_error(403)
            return False

        if self.command == "GET" and self.path == "/open/" + ticket:
            self.send_response(303)
            self.send_header("Location", "/")
            self.send_header("Content-Length", "0")
            self.send_header("Connection", "close")
            self.send_header("Set-Cookie", f"{name}={ticket}; HttpOnly; SameSite=Strict; Path=/")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            return False

        try:
            cookies = SimpleCookie(self.headers.get("Cookie", ""))

        except CookieError:
            cookies = SimpleCookie()

        if (name not in cookies or cookies[name].value != ticket or self.path.split("?")[0] == "/api/result"
                or self.headers.get("Origin", self.server.origin) != self.server.origin):
            self.send_error(403)
            return False

        return True


def Source(root: Path) -> Path:
    """Select a single manifest layout without reading arbitrary instructor folders."""

    sources = []

    for name in ("courses", "preview"):
        source = Plain(root / name)

        if not source.is_dir():

            continue

        for folder in source.iterdir():
            if Plain(folder).is_dir() and Plain(folder / "course.json").is_file():
                if name == "preview" and PrivateJson(folder / "course.json")["id"] != folder.name:
                    raise ValueError("Preview folder and course ID differ")

                if source not in sources:
                    sources.append(source)

    if len(sources) > 1:
        raise ValueError("Choose one manifest directory")

    return sources[0] if sources else root / "courses"


@contextmanager
def Rehearse(repository: Path, port: int = 0):
    """Serve external manifests without building inside either checkout."""

    if repository.drive.startswith("\\\\"):
        raise ValueError("Use a local course checkout")

    root = Plain(repository).resolve(strict=True)

    if root.is_relative_to(ROOT) or not Plain(root / "courses").is_dir():
        raise ValueError("Choose a separate checkout with a courses directory")

    source = Source(root)

    with TemporaryDirectory(prefix="academy-preview-") as directory:
        work = Path(directory)

        if work.is_relative_to(ROOT) or work.is_relative_to(root):
            raise ValueError("Set the system temporary directory outside both repositories")

        sample = not any(source.glob("*/course.json"))

        if sample:
            from .sample import Example

            plans = list(source.glob("*/plan.json"))

            if len(plans) != 1 or PrivateJson(plans[0]).get("stage") != "inventory":
                raise ValueError("No course manifest found")

            source = work / "synthetic"
            Example(source)

        dist = work / "site"
        Build(source=source, dist=dist, rehearsal=True)
        index = dist / "public/index.html"
        session = secrets.token_hex(12)
        html = index.read_text(encoding="utf-8").replace(
            'lang="en" data-theme', f'lang="en" data-rehearsal="{session}" data-theme'
        ).replace("form-action https://auth.robokassa.ru", "form-action 'none'")
        index.write_text(html, encoding="utf-8")

        with Create(port, SQLite(work / "practice.db"), dist, handler=PrivateHandler) as server:
            server.ticket = secrets.token_urlsafe(32)
            server.cookie_name = "preview-" + session
            server.app.cookie_prefix = server.cookie_name + "-"
            server.start_url = server.origin + "/open/" + server.ticket
            server.sample = sample
            yield server
