"""Check synthetic roles, denominators, reconciliation and aggregate-only output."""

import pytest

from academy.reporting import Attempt, OrderState, Reports, View


def ReportsForTest():
    """Assign three independent synthetic viewers."""

    return Reports({1: frozenset({View.DELIVERY}), 2: frozenset({View.LEARNING}), 3: frozenset({View.SERVICE})})


def test_SeparateViews():
    """Check permission before touching any source, without a shared default account."""

    def Unread():
        """Fail on any attempt to materialize the input."""

        raise AssertionError("Unexpected data access")
        yield

    reports = ReportsForTest()

    for viewer in (None, False, True, 0, 1, 2, 3, 4):
        if type(viewer) is not int or viewer != 1:
            with pytest.raises(PermissionError):
                reports.Delivery(viewer, Unread(), Unread())

        if type(viewer) is not int or viewer != 2:
            with pytest.raises(PermissionError):
                reports.Learning(viewer, Unread())

        if type(viewer) is not int or viewer != 3:
            with pytest.raises(PermissionError):
                reports.Service(viewer, Unread())

    with pytest.raises(ValueError):
        Reports({0: frozenset({View.LEARNING})})


def test_InvoiceReconciliation():
    """Do not hide mismatched grants behind matching totals."""

    rows = [OrderState(101, "paid", True), OrderState(102, "paid", False),
            OrderState(103, "pending", False), OrderState(104, "revoked", False)]
    reports = ReportsForTest()
    assert reports.Delivery(1, rows, reversed(rows)) == {
        "invoices": 4, "states": {"pending": 1, "paid": 2, "failed": 0, "revoked": 1},
        "delivered": 1, "awaiting_delivery": 1,
    }

    for bad in (rows[1:], rows + rows, [OrderState(101, "revoked", True)],
                [OrderState(101, "paid", False), OrderState(102, "paid", True), *rows[2:]]):
        with pytest.raises(ValueError):
            reports.Delivery(1, rows, bad)


def test_LearningCounts():
    """Repeated successes do not turn one learner into several people."""

    reports = ReportsForTest()
    events = [Attempt(110, 91, False), Attempt(111, 91, True), Attempt(112, 91, True), Attempt(113, 92, False)]
    assert reports.Learning(2, events + events) == dict(attempts=4, passes=2, learners=2, successful_learners=1)
    assert reports.Learning(2, []) == dict(attempts=0, passes=0, learners=0, successful_learners=0)

    with pytest.raises(ValueError):
        reports.Learning(2, [*events, Attempt(110, 92, True)])

    assert reports.Service(3, ["exam", "lab", "lab"]) == dict(access=0, lesson=0, lab=2, exam=1)

    with pytest.raises(ValueError):
        reports.Service(3, ["tab_duration"])
