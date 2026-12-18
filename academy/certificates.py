"""Connect the six-step demo to the private print registry on the simulator only."""

import json
import sqlite3
from contextlib import closing
from functools import cache
from threading import Lock

from playwright.sync_api import Error as BrowserError
from playwright.sync_api import sync_playwright

from .api import Json, Reply
from .completion_view import DEMO_TEMPLATE, RenderStatus
from .documents import Lookup, Prepare, Registry
from .payments import Refused
from .verification import POLICY, STATUS_PATH

STEPS = ("flash", "silence", "fractions", "beacon", "drift", "watch")


@cache
def PrinterReady() -> bool:
    """Offer the local feature only if Playwright can actually start the offline renderer."""

    try:
        with sync_playwright() as engine:
            browser = engine.chromium.launch(args=["--disable-background-networking", "--host-resolver-rules=MAP * ~NOTFOUND"])
            browser.close()

        return True

    except (BrowserError, OSError):
        return False


def Supported(course: dict) -> bool:
    """Never advertise this local experiment for other courses or completion rules."""

    return (course.get("id") == "zero" and course.get("access") == "demo" and course.get("cover") == "lumen"
            and course.get("completion") == "all" and not course.get("open_modules")
            and course.get("content_version") == 3 and course.get("assessment_version") == 2
            and tuple(step["id"] for step in course["steps"]) == STEPS
            and [step["kind"] for step in course["steps"]] == ["lesson"] * 3 + ["lab"] * 2 + ["exam"])


def Matches(actual, examples: list) -> bool:
    """Apply the same numerical tolerance as the browser without running a notebook."""

    return (isinstance(actual, list) and len(actual) == len(examples) > 0
            and all(type(value) in (float, int) and -1e9 < value < 1e9
                    and abs(value - test["expected"]) <= 1e-8 for value, test in zip(actual, examples)))


class CourseRegistry(Registry):
    """Issue only against the real simulator assessment and both numeric checks for each lab."""

    def Print(self, subject: str, course: dict, labs: dict, lang: str, work: dict) -> Reply:
        """Check evidence on first request and return the original on subsequent requests."""

        row = self._db.execute("SELECT token FROM samples WHERE subject=? AND state='active'", (subject,)).fetchone()

        if row:
            token = row[0]
            pdf = self.Download(subject)

        else:
            missing = [step["id"] for step in course["steps"][:3]
                       if work.get(step["id"]) != step["quiz"]["correct"]]
            missing.extend(key for key, tests in labs.items() if not Matches(work.get(key), tests))
            passed = self._db.execute("SELECT 1 FROM passed WHERE subject=? AND edition=?",
                                      (subject, course["assessment_version"])).fetchone()

            if not passed:
                missing.append("watch")

            if missing:
                return Json(missing=missing)

            token, pdf = self.RegisterVerified(subject, "six-steps-v1", course, lang, 1, DEMO_TEMPLATE)

        return Reply(pdf, "application/pdf", headers={
            "Content-Disposition": 'attachment; filename="academy-demo.pdf"',
            "X-Academy-Verification": "/verify/" + token,
        })


class Certificates:
    """Keep local print inputs and a pass flag separate from order data and progress exports."""

    def __init__(self, app):
        """Use only the current trusted course and its private lab specifications."""

        self.course = app.courses["zero"]
        self.path = app.db.path.with_suffix(".certificates.db")
        self.origin = app.origin
        self.lock = Lock()
        self.labs = {key: json.loads(app.Material("zero", key + ".json").body)["examples"] for key in STEPS[3:5]}

        with closing(sqlite3.connect(self.path)) as db:
            Prepare(db)
            db.execute("CREATE TABLE IF NOT EXISTS passed (subject TEXT, edition INTEGER, PRIMARY KEY(subject, edition))")

    def Pass(self, subject: str) -> None:
        """Remember a server-graded pass without storing answers or marks from the browser."""

        with closing(sqlite3.connect(self.path, timeout=30)) as db, db:
            db.execute("INSERT OR IGNORE INTO passed VALUES (?, ?)", (subject, self.course["assessment_version"]))

    def Download(self, subject: str, payload: dict) -> Reply:
        """Allow no client-supplied identity, grade, template, title, code or verification link."""

        if (payload.keys() != {"lang", "work"} or payload["lang"] not in ("en", "ru")
                or not isinstance(payload["work"], dict) or not payload["work"].keys() <= set(STEPS[:-1])):
            raise Refused

        with self.lock, closing(sqlite3.connect(self.path)) as db:
            registry = CourseRegistry(db, self.origin)
            return registry.Print(subject, self.course, self.labs, payload["lang"], payload["work"])

    def Status(self, path: str) -> Reply:
        """Show the same read-only verification page as the independent local verifier."""

        match = STATUS_PATH.fullmatch(path)

        with closing(sqlite3.connect(self.path)) as db:
            record = Lookup(db, match[1]) if match else None

        return Reply(RenderStatus(record).encode(), "text/html", 200 if record else 404, {
            "Content-Security-Policy": POLICY,
            "X-Robots-Tag": "noindex, nofollow, noarchive",
            "Cross-Origin-Resource-Policy": "same-origin",
        })
