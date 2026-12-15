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
from .completion_view import RenderPdf

COURSE = Path(__file__).resolve().parents[1] / "courses/zero/course.json"
SCHEMA = """
CREATE TABLE IF NOT EXISTS samples (
    token TEXT PRIMARY KEY, subject TEXT NOT NULL, decision TEXT NOT NULL,
    details TEXT NOT NULL, sha256 TEXT NOT NULL, pdf BLOB NOT NULL, checksum TEXT NOT NULL,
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


class Samples:
    """Retain the original PDF and issue metadata independently of the current catalog."""

    def __init__(self, database: sqlite3.Connection, service: Completion, origin: str):
        """Use a private synthetic database and a loopback verifier on a fixed port."""

        if not re.fullmatch(r"http://127\.0\.0\.1:[1-9][0-9]{0,4}", origin) or int(origin.rsplit(":", 1)[1]) > 65535:
            raise ValueError("Expected the local verifier")

        if database.autocommit != sqlite3.LEGACY_TRANSACTION_CONTROL or database.in_transaction:
            raise ValueError("Expected an idle SQLite connection with legacy transaction control")

        self._db = database
        self._lock = RLock()
        self._service = service
        self._origin = origin
        database.executescript(SCHEMA)

    def Issue(self, subject: str, decision_id: str, *, requested: bool = False) -> str:
        """Require an explicit request and a replayed eligible decision for first issuance."""

        return self.Create(subject, decision_id, requested, None)

    def Replace(self, subject: str, decision_id: str, token: str, *, requested: bool = False) -> str:
        """Retire the current sample only when the replacement can be committed."""

        if not isinstance(token, str) or not token:
            raise ValueError("Expected the original record")

        return self.Create(subject, decision_id, requested, token)

    def Create(self, subject: str, decision_id: str, requested: bool, previous: str | None) -> str:
        """Use only the synthetic demonstration product. There is no optional purchase path."""

        if requested is not True:
            raise ValueError("Explicit choice required")

        decision = self._service.Replay(subject, decision_id)
        course = json.loads(COURSE.read_bytes())

        if (not decision.eligible or decision.course_id != "zero" or course["id"] != decision.course_id
                or course["access"] != "demo" or course.get("content_version", 1) != decision.content_version
                or course.get("assessment_version", 1) != decision.assessment_version):
            raise ValueError("No matching eligible demo record")

        with self._lock, self._db:
            self._db.execute("BEGIN IMMEDIATE")

            if previous is None:
                if self._db.execute("SELECT 1 FROM samples WHERE subject=?", (subject,)).fetchone():
                    raise ValueError("A document was already issued")

            else:
                self.Retire(subject, previous, "replaced")

            token = secrets.token_urlsafe(32)
            details = dict(course_lang=decision.course_lang, title=course["title"][decision.course_lang],
                           issued=datetime.now(UTC).date().isoformat(), content_version=decision.content_version,
                           assessment_version=decision.assessment_version, revision=decision.revision)
            pdf = RenderPdf(details.copy(), self._origin + "/verify/" + token)

            if not pdf.startswith(b"%PDF-") or not pdf.rstrip().endswith(b"%%EOF"):
                raise ValueError("Incomplete PDF")

            payload = json.dumps(details)
            digest = Digest(pdf)
            checksum = Checksum(token, subject, decision_id, payload, digest)
            self._db.execute("INSERT INTO samples VALUES (?, ?, ?, ?, ?, ?, ?, 'active')",
                             (token, subject, decision_id, payload, digest, pdf, checksum))
            return token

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
            row = Read(self._db, token)

        if not row:
            raise ValueError("No current sample")

        return row[2]

    def Verify(self, token: str) -> dict | None:
        """Expose only fixed issue fields and the expected digest for an active reference."""

        with self._lock:
            return Lookup(self._db, token)


def Read(database: sqlite3.Connection, token: str) -> tuple[str, str, bytes] | None:
    """Check the stored PDF and its immutable metadata together."""

    if type(token) is not str or not re.fullmatch(r"[a-zA-Z0-9_-]{43}", token):
        return None

    row = database.execute("SELECT details, sha256, pdf, subject, decision, checksum "
                           "FROM samples WHERE token=? AND state='active'",
                           (token,)).fetchone()

    if not row or Digest(row[2]) != row[1] or Checksum(token, row[3], row[4], row[0], row[1]) != row[5]:
        return None

    return row[0], row[1], row[2]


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
