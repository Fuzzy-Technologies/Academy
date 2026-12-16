"""Rehearse separate aggregate views on transient synthetic inputs."""

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from enum import Enum

STATES = ("pending", "paid", "failed", "revoked")
ISSUES = ("access", "lesson", "lab", "exam")


class View(Enum):
    """Grant an individual only the required report types."""

    DELIVERY = "delivery"
    LEARNING = "learning"
    SERVICE = "service"


@dataclass(frozen=True)
class Attempt:
    """Represent one synthetic submission within one exercise and edition."""

    submission: int
    learner: int
    passed: bool


@dataclass(frozen=True)
class OrderState:
    """Represent the latest state of a single synthetic invoice."""

    invoice: int
    status: str
    delivered: bool


def Positive(value: int) -> bool:
    """Reject missing and non-integral synthetic ordinals."""

    return type(value) is int and value > 0


def Snapshot(events: Iterable[OrderState]) -> dict[int, OrderState]:
    """Require one unambiguous current state per invoice in the selected cohort."""

    result = {}

    for row in events:
        if (not Positive(row.invoice) or row.invoice in result or row.status not in STATES
                or type(row.delivered) is not bool or row.delivered and row.status != "paid"):
            raise ValueError("Invalid invoice state")

        result[row.invoice] = row

    return result


class Reports:
    """Check trusted individual assignments before consuming a selected source."""

    def __init__(self, assignments: dict[int, frozenset[View]]):
        """Snapshot grants supplied by the offline harness without any implicit role."""

        self.grants = {person: frozenset(views) for person, views in assignments.items()}

        if any(not Positive(person) or not views <= set(View) for person, views in self.grants.items()):
            raise ValueError("Invalid assignment")

    def Require(self, viewer: int | None, view: View) -> None:
        """Deny unassigned or anonymous callers before reading report data."""

        if viewer is None or not Positive(viewer) or view not in self.grants.get(viewer, frozenset()):
            raise PermissionError("View unavailable")

    def Delivery(self, viewer: int | None, orders: Iterable[OrderState], ledger: Iterable[OrderState]) -> dict:
        """Count each invoice once and highlight paid orders awaiting delivery."""

        self.Require(viewer, View.DELIVERY)
        current = Snapshot(orders)

        if current != Snapshot(ledger):
            raise ValueError("Reconcile invoice states before reporting")

        totals = Counter(row.status for row in current.values())
        grants = sum(row.delivered for row in current.values())

        return dict(invoices=len(current), states={name: totals[name] for name in STATES},
                    delivered=grants, awaiting_delivery=totals["paid"] - grants)

    def Learning(self, viewer: int | None, attempts: Iterable[Attempt]) -> dict:
        """Count submissions and distinct learners separately within one exercise."""

        self.Require(viewer, View.LEARNING)
        recorded: dict[int, Attempt] = {}

        for event in attempts:
            if (not Positive(event.submission) or not Positive(event.learner) or type(event.passed) is not bool
                    or recorded.setdefault(event.submission, event) != event):
                raise ValueError("Inconsistent submission")

        learners = {event.learner for event in recorded.values()}
        passed = {event.learner for event in recorded.values() if event.passed}

        return dict(attempts=len(recorded), passes=sum(event.passed for event in recorded.values()),
                    learners=len(learners), successful_learners=len(passed))

    def Service(self, viewer: int | None, categories: Iterable[str]) -> dict:
        """Summarize accepted issue categories without interpreting them as people."""

        self.Require(viewer, View.SERVICE)
        totals: Counter[str] = Counter()

        for category in categories:
            if category not in ISSUES:
                raise ValueError("Unknown problem category")

            totals[category] += 1

        return {key: totals[key] for key in ISSUES}
