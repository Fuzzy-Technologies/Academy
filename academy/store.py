"""Serializable key-value operations shared by local and hosted adapters."""

import json
import sqlite3
from contextlib import closing
from pathlib import Path

LOCAL = Path(".local/academy.db")


class SQLite:
    """A small local database with explicit writer serialization."""

    def __init__(self, path=LOCAL, *, read_only=False):
        """Create only the selected local pilot database."""

        self.path = path
        self.read_only = read_only

        if read_only:
            return

        path.parent.mkdir(parents=True, exist_ok=True)

        with closing(sqlite3.connect(path)) as db:
            db.execute("CREATE TABLE IF NOT EXISTS records (k TEXT PRIMARY KEY, v TEXT NOT NULL)")

    def Run(self, operation):
        """Commit a complete business transaction or roll it back."""

        if self.read_only:
            uri = self.path.resolve(strict=True).as_uri() + "?mode=ro"

            with closing(sqlite3.connect(uri, uri=True, timeout=10)) as db, db:
                db.execute("BEGIN")
                columns = list(db.execute("PRAGMA table_info(records)"))
                expected = [(0, "k", "TEXT", 0, None, 1), (1, "v", "TEXT", 1, None, 0)]

                if columns != expected:
                    raise ValueError("Expected the existing pilot schema")

                return operation(LocalTx(db))

        with closing(sqlite3.connect(self.path, timeout=10)) as db, db:
            db.execute("BEGIN IMMEDIATE")

            return operation(LocalTx(db))


class LocalTx:
    """Store JSON records under opaque, namespaced keys."""

    def __init__(self, db):
        """Bind one operation to its current connection."""

        self.db = db

    def Get(self, key):
        """Read a record without creating it."""

        row = self.db.execute("SELECT v FROM records WHERE k=?", (key,)).fetchone()

        return json.loads(row[0]) if row else None

    def Put(self, key, value):
        """Replace one record inside the active transaction."""

        if value is None:
            self.db.execute("DELETE FROM records WHERE k=?", (key,))

            return

        self.db.execute("INSERT OR REPLACE INTO records VALUES (?,?)", (key, json.dumps(value)))

    def Page(self, after, end, limit):
        """Read a bounded key range without visiting orders or progress."""

        rows = self.db.execute("SELECT k,v FROM records WHERE k>? AND k<? ORDER BY k LIMIT ?", (after, end, limit))

        return [(key, json.loads(value)) for key, value in rows]

    def Orders(self):
        """Export purchases without sessions or temporary identifiers."""

        rows = self.db.execute("SELECT v FROM records WHERE k LIKE 'o:%' ORDER BY k")

        return [json.loads(row[0]) for row in rows]
