"""Verify offer limits, eligibility and transactional replay with disposable synthetic facts."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

import pytest

from academy.offer_demo import Campaign, Fingerprint, Finish, Issue, Revoke, RevokeIssued
from academy.store import SQLite

PAIR = Campaign("sample", "initial", "advanced", 2, 200)


def Qualify(store, person):
    """Give one synthetic participant both independent facts."""

    store.Run(lambda tx: tx.Put(f"practice:initial:{person}:purchase", "paid"))
    store.Run(lambda tx: tx.Put(f"practice:initial:{person}:completion", True))


def test_OfferConcurrency(tmp_path):
    """Collapse overlapping completion and redemption attempts to one transition each."""

    store = SQLite(tmp_path / "demo.db")
    Qualify(store, 1)

    with ThreadPoolExecutor(max_workers=8) as pool:
        codes = list(pool.map(lambda _: store.Run(lambda tx: Issue(tx, PAIR, 1, 100)), range(12)))
        code, = [value for value in codes if value is not None]
        assert not store.Run(lambda tx: Finish(tx, code, 101, redeem_for="other"))
        results = list(pool.map(lambda _: store.Run(
            lambda tx: Finish(tx, code, 101, redeem_for="advanced")), range(12)))

    assert sum(results) == 1
    assert store.Run(lambda tx: Issue(tx, PAIR, 1, 102)) is None
    assert not store.Run(lambda tx: Revoke(tx, code, 102))
    audit = store.Run(lambda tx: tx.Get("offer:" + Fingerprint(code)))
    assert (audit["state"], audit["issued"], audit["finished"]) == ("redeemed", 100, 101)
    assert code not in str(audit)
    assert not store.Run(lambda tx: tx.Orders())


def test_OfferBoundaries(tmp_path):
    """Check mismatched facts, expiry, revocation, capacity and withdrawal of eligibility."""

    store = SQLite(tmp_path / "demo.db")
    store.Run(lambda tx: tx.Put("practice:initial:1:purchase", "paid"))
    store.Run(lambda tx: tx.Put("practice:initial:2:completion", True))

    for person in (1, 2, 3):
        assert store.Run(lambda tx: Issue(tx, PAIR, person, 100)) is None
        Qualify(store, person)

    code = store.Run(lambda tx: Issue(tx, PAIR, 1, 100))
    assert not store.Run(lambda tx: Finish(tx, code, 99, redeem_for="advanced"))
    assert not store.Run(lambda tx: Finish(tx, code, 200, redeem_for="advanced"))
    assert store.Run(lambda tx: Issue(tx, PAIR, 2, 200)) is None
    second = store.Run(lambda tx: Issue(tx, PAIR, 2, 100))
    assert store.Run(lambda tx: Revoke(tx, second, 105))
    assert not store.Run(lambda tx: Finish(tx, second, 110, redeem_for="advanced"))
    assert store.Run(lambda tx: Issue(tx, PAIR, 3, 100)) is None

    with pytest.raises(ValueError):
        store.Run(lambda tx: Issue(tx, replace(PAIR, limit=4), 3, 100))

    alternative = replace(PAIR, name="second", expires=None)
    third = store.Run(lambda tx: Issue(tx, alternative, 3, 300))
    store.Run(lambda tx: tx.Put("practice:initial:3:purchase", "revoked"))
    assert not store.Run(lambda tx: Finish(tx, third, 301, redeem_for="advanced"))


def test_OfferRollback(tmp_path):
    """Roll back all issue records if the enclosing operation cannot commit."""

    store = SQLite(tmp_path / "demo.db")
    Qualify(store, 1)

    def Interrupted(tx):
        """Simulate failure after all writes."""

        assert Issue(tx, PAIR, 1, 100)
        raise RuntimeError("Interrupted")

    with pytest.raises(RuntimeError):
        store.Run(Interrupted)

    assert store.Run(lambda tx: Issue(tx, PAIR, 1, 100))

    with pytest.raises(ValueError):
        replace(PAIR, target=PAIR.source)

    with pytest.raises(ValueError):
        store.Run(lambda tx: Revoke(tx, "bad format", 150))


def test_WithdrawByIssuance(tmp_path):
    """Cancel an outstanding transfer after refund without retaining or asking for the code."""

    store = SQLite(tmp_path / "demo.db")
    Qualify(store, 1)
    Qualify(store, 2)
    first = store.Run(lambda tx: Issue(tx, PAIR, 1, 100))
    second = store.Run(lambda tx: Issue(tx, PAIR, 2, 100))
    store.Run(lambda tx: tx.Put("practice:initial:1:purchase", "revoked"))
    assert not store.Run(lambda tx: RevokeIssued(tx, PAIR, 3, 110))
    assert not store.Run(lambda tx: RevokeIssued(tx, PAIR, 1, 99))

    with pytest.raises(ValueError):
        store.Run(lambda tx: RevokeIssued(tx, replace(PAIR, target="other"), 1, 110))

    with pytest.raises(ValueError):
        store.Run(lambda tx: RevokeIssued(tx, PAIR, True, 110))

    def Misdirected(tx):
        """Simulate a marker pointing at someone else's issue in the same campaign."""

        tx.Put("offer-issued:sample:1", Fingerprint(second))
        RevokeIssued(tx, PAIR, 1, 110)

    with pytest.raises(ValueError, match="assignment"):
        store.Run(Misdirected)

    assert store.Run(lambda tx: RevokeIssued(tx, PAIR, 1, 110))
    assert not store.Run(lambda tx: RevokeIssued(tx, PAIR, 1, 111))
    Qualify(store, 1)
    assert not store.Run(lambda tx: Finish(tx, first, 112, redeem_for="advanced"))
    assert store.Run(lambda tx: Issue(tx, PAIR, 1, 113)) is None
    assert store.Run(lambda tx: Finish(tx, second, 112, redeem_for="advanced"))
    assert not store.Run(lambda tx: RevokeIssued(tx, PAIR, 2, 113))


def test_CompetingDecisions(tmp_path):
    """Commit only one decision when cancellation and redemption arrive together."""

    store = SQLite(tmp_path / "demo.db")
    Qualify(store, 1)
    code = store.Run(lambda tx: Issue(tx, PAIR, 1, 100))

    with ThreadPoolExecutor(max_workers=2) as pool:
        cancel = pool.submit(store.Run, lambda tx: RevokeIssued(tx, PAIR, 1, 110))
        use = pool.submit(store.Run, lambda tx: Finish(tx, code, 110, redeem_for="advanced"))
        assert cancel.result() != use.result()

    record = store.Run(lambda tx: tx.Get("offer:" + Fingerprint(code)))
    assert record["state"] == ("revoked" if cancel.result() else "redeemed")
    assert record["finished"] == 110 and code not in str(record)
    assert not store.Run(lambda tx: tx.Orders())
