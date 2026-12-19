"""Private Course 0 sample documents. Only a trusted local caller can issue or change a record."""

import hashlib
import json
import re
import secrets
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from threading import RLock

from .completion import CheckSubject, Completion
from .completion_view import TEMPLATE, PrintDates, RenderPdf

COURSE = Path(__file__).resolve().parents[1] / "courses/zero/course.json"
SCHEMA = """
CREATE TABLE IF NOT EXISTS samples (
    token TEXT PRIMARY KEY, subject TEXT NOT NULL, decision TEXT NOT NULL,
    details TEXT NOT NULL, sha256 TEXT NOT NULL, checksum TEXT NOT NULL,
    state TEXT NOT NULL CHECK(state IN ('active', 'replaced', 'revoked'))
);
CREATE UNIQUE INDEX IF NOT EXISTS current_sample ON samples(subject) WHERE state='active';
"""


def Digest(data: bytes) -> str:
    """Bind the verification response to the exact original bytes."""

    return hashlib.sha256(data).hexdigest()


def Checksum(token: str, subject: str, decision: str, details: str, digest: str) -> str:
    """Detect accidental disagreement between the private record and its PDF."""

    return Digest(json.dumps([token, subject, decision, details, digest]).encode())


def Prepare(database: sqlite3.Connection) -> None:
    """Compact old local demo rows atomically, retaining only their immutable print inputs."""

    database.executescript(SCHEMA)

    if not any(column[1] == "pdf" for column in database.execute("PRAGMA table_info(samples)")):
        return

    database.execute("PRAGMA secure_delete=ON")

    with database:
        database.execute("BEGIN IMMEDIATE")
        records = database.execute("SELECT token, subject, decision, details, sha256, pdf, checksum FROM samples")

        for token, subject, decision, payload, digest, pdf, checksum in records:
            if Checksum(token, subject, decision, payload, digest) != checksum or Digest(pdf) != digest:
                raise ValueError("Invalid original sample")

            match = re.search(rb"(http://127\.0\.0\.1:[1-9][0-9]{0,4})/verify/" + re.escape(token.encode()), pdf)

            if not match:
                raise ValueError("Original verification link missing")

            data = json.loads(payload)
            data.update(template=1 if "course_lang" in data else 0,
                        dates=PrintDates(pdf), origin=match[1].decode("ascii"))
            payload = json.dumps(data)
            checksum = Checksum(token, subject, decision, payload, digest)
            database.execute("UPDATE samples SET details=?, checksum=? WHERE token=?", (payload, checksum, token))

        database.execute("ALTER TABLE samples DROP COLUMN pdf")

    database.execute("VACUUM")


def PrintSample(details: dict, token: str) -> bytes:
    """Render a private document in memory from the pinned layout and issuance record."""

    pdf = RenderPdf(details, details["origin"] + "/verify/" + token)

    if not pdf.startswith(b"%PDF-") or not pdf.rstrip().endswith(b"%%EOF"):
        raise ValueError("Incomplete PDF")

    return pdf


class Registry:
    """Keep immutable print inputs and a digest, never an individual PDF."""

    def __init__(self, database: sqlite3.Connection, origin: str):
        """Use a private synthetic database and a loopback verifier on a fixed port."""

        if not re.fullmatch(r"http://127\.0\.0\.1:[1-9][0-9]{0,4}", origin) or int(origin.rsplit(":", 1)[1]) > 65535:
            raise ValueError("Expected the local verifier")

        if database.autocommit != sqlite3.LEGACY_TRANSACTION_CONTROL or database.in_transaction:
            raise ValueError("Expected an idle SQLite connection with legacy transaction control")

        self._db = database
        self._lock = RLock()
        self._origin = origin
        Prepare(database)

    def RegisterVerified(self, subject: str, decision_id: str, course: dict, lang: str, revision: int,
                         template: int, previous: str | None = None, holder: str | None = None) -> tuple[str, bytes]:
        """Commit a verified issuance and return the first print without a second render."""

        CheckSubject(subject)

        with self._lock, self._db:
            self._db.execute("BEGIN IMMEDIATE")

            if previous is None:
                if self._db.execute("SELECT 1 FROM samples WHERE subject=?", (subject,)).fetchone():
                    raise ValueError("A document was already issued")

            else:
                self.Retire(subject, previous, "replaced")

            token = secrets.token_urlsafe(32)
            now = datetime.now(UTC)
            details = dict(course_lang=lang, title=course["title"][lang],
                           issued=now.date().isoformat(), content_version=course["content_version"],
                           assessment_version=course["assessment_version"], revision=revision,
                           template=template, origin=self._origin, dates=[now.strftime("%Y%m%d%H%M%S")] * 2,
                           holder=holder)
            payload = json.dumps(details)
            pdf = PrintSample(details, token)
            digest = Digest(pdf)
            checksum = Checksum(token, subject, decision_id, payload, digest)
            self._db.execute("INSERT INTO samples VALUES (?, ?, ?, ?, ?, ?, 'active')",
                             (token, subject, decision_id, payload, digest, checksum))
            return token, pdf

    def Retire(self, subject: str, token: str, state: str) -> None:
        """Require the active record to belong to the authenticated synthetic subject."""

        CheckSubject(subject)

        if type(token) is not str or state not in ("replaced", "revoked"):
            raise ValueError("Expected a current record and a terminal state")

        changed = self._db.execute("UPDATE samples SET state=? WHERE subject=? AND token=? AND state='active'",
                                   (state, subject, token))

        if changed.rowcount != 1:
            raise ValueError("Current sample required")

    def Revoke(self, subject: str, token: str) -> None:
        """Invalidate the link and future downloads without modifying downloaded files."""

        with self._lock, self._db:
            self.Retire(subject, token, "revoked")

    def Current(self, subject: str) -> str:
        """Resolve the current reference only for a trusted local caller."""

        CheckSubject(subject)

        with self._lock:
            row = self._db.execute("SELECT token FROM samples WHERE subject=? AND state='active'",
                                   (subject,)).fetchone()

        if not row:
            raise ValueError("No current sample")

        return row[0]

    def Download(self, subject: str) -> bytes:
        """Return the same private file on every authorized request."""

        with self._lock:
            token = self.Current(subject)
            row = Read(self._db, token, subject)

        if not row:
            raise ValueError("No current sample")

        pdf = PrintSample(json.loads(row[0]), token)

        if Digest(pdf) != row[1]:
            raise ValueError("Generated file differs from the original sample")

        with self._lock:
            if Read(self._db, token, subject) != row:
                raise ValueError("Sample retired during rendering")

        return pdf

    def Verify(self, token: str) -> dict | None:
        """Expose only fixed issue fields and the expected digest for an active reference."""

        with self._lock:
            return Lookup(self._db, token)


class Samples(Registry):
    """Issue only against a replayed decision from the separate assessment pilot."""

    def __init__(self, database: sqlite3.Connection, service: Completion, origin: str):
        """Keep the original assessment service as the sole authority for this pilot."""

        super().__init__(database, origin)
        self._service = service

    def Issue(self, subject: str, decision_id: str, *, requested: bool = False,
              holder: str | None = None) -> str:
        """Require an explicit request and a replayed eligible decision for first issuance."""

        return self.Create(subject, decision_id, requested, None, holder)

    def Replace(self, subject: str, decision_id: str, token: str, *, requested: bool = False,
                holder: str | None = None) -> str:
        """Retire the current sample only when the replacement can be committed."""

        if not isinstance(token, str) or not token:
            raise ValueError("Expected the original record")

        return self.Create(subject, decision_id, requested, token, holder)

    def Create(self, subject: str, decision_id: str, requested: bool, previous: str | None,
               holder: str | None) -> str:
        """Use only the synthetic demonstration product. There is no optional purchase path."""

        if requested is not True:
            raise ValueError("Explicit choice required")

        decision = self._service.Replay(subject, decision_id)
        course = json.loads(COURSE.read_bytes())

        if (not decision.eligible or decision.course_id != "zero" or course["id"] != decision.course_id
                or course["access"] != "demo" or course.get("content_version", 1) != decision.content_version
                or course.get("assessment_version", 1) != decision.assessment_version):
            raise ValueError("No matching eligible demo record")

        token, _ = self.RegisterVerified(subject, decision_id, course, decision.course_lang, decision.revision,
                                         TEMPLATE, previous, holder)
        return token


def Read(database: sqlite3.Connection, token: str, subject: str | None = None) -> tuple[str, str] | None:
    """Check the original immutable inputs and file digest without rendering anything."""

    if type(token) is not str or not re.fullmatch(r"[a-zA-Z0-9_-]{43}", token):
        return None

    row = database.execute("SELECT details, sha256, subject, decision, checksum "
                           "FROM samples WHERE token=? AND state='active'",
                           (token,)).fetchone()

    if not row:
        return None

    details, digest, owner, decision, checksum = row

    if subject is not None and owner != subject:
        return None

    if Checksum(token, owner, decision, details, digest) != checksum:
        return None

    return details, digest


def Lookup(database: sqlite3.Connection, token: str) -> dict | None:
    """Use the same minimal read on live and isolated copies."""

    row = Read(database, token)

    if not row:
        return None

    details = json.loads(row[0])
    # A legacy document retains its two original titles and its original file digest.
    titles = ("course_lang", "title") if "course_lang" in details else ("title_en", "title_ru")
    public = {key: details[key] for key in (*titles, "issued", "content_version", "assessment_version", "revision")}
    return dict(public, sha256=row[1])


def CheckRestored(image: bytes, trusted_digest: str, token: str) -> dict | None:
    """Check a trusted synthetic SQLite image against its independent current checkpoint in memory."""

    if Digest(image) != trusted_digest:
        raise ValueError("Current independent checkpoint required")

    with closing(sqlite3.connect(":memory:")) as database:
        database.deserialize(image)

        if database.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise ValueError("Invalid restored registry")

        database.execute("PRAGMA query_only=ON")
        return Lookup(database, token)
