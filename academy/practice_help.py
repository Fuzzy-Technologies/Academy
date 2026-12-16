"""Count a bounded set of synthetic Course 0 problems in loopback memory only."""

import json
import threading
import time
from collections.abc import Iterator

from .api import Reply
from .identity import UniqueFields

WINDOW = 600
LIMIT = 4


class PracticeReports:
    """Keep distinct approved issues for one window without learner or request identifiers."""

    def __init__(self, courses: dict, clock=time.monotonic):
        """Derive the report vocabulary from the synthetic demo."""

        course = courses.get("zero")

        if not course or course["access"] != "demo":
            raise ValueError("Only the synthetic demo accepts practice reports")

        self.allowed = {
            ("zero", course["content_version"], step["id"], category)
            for step in course["steps"] for category in (step["kind"], "access")
        }
        self.clock = clock
        self.lock = threading.Lock()
        self.start = clock()
        self.seen: set[tuple] = set()

    def Categories(self) -> Iterator[str]:
        """Yield only the current categories after the local report reader requests data."""

        with self.lock:
            if self.clock() - self.start >= WINDOW:
                self.seen.clear()

            categories = sorted(category for _, _, _, category in self.seen)

        yield from categories

    def Accept(self, body: bytes) -> Reply:
        """Reject extra fields and suppress repeats before consuming the shared quota."""

        if len(body) > 512:
            return Reply(b"{}", status=400)

        try:
            data = json.loads(body.decode("utf-8"), object_pairs_hook=UniqueFields)

        except (ValueError, RecursionError):
            return Reply(b"{}", status=400)

        fields = ("course", "revision", "step", "category")

        if (not isinstance(data, dict) or set(data) != set(fields) or type(data["revision"]) is not int
                or not all(isinstance(data[field], str) for field in ("course", "step", "category"))):
            return Reply(b"{}", status=400)

        key = tuple(data[field] for field in fields)

        if key not in self.allowed:
            return Reply(b"{}", status=400)

        with self.lock:
            now = self.clock()

            if now - self.start >= WINDOW:
                self.start = now
                self.seen.clear()

            if key not in self.seen and len(self.seen) >= LIMIT:
                return Reply(b"{}", status=429)

            self.seen.add(key)

        return Reply(b"{}", status=202)
