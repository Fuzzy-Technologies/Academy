"""Exercise private, synthetic grading independently of browser progress or any checkout."""

import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from fractions import Fraction
from unittest.mock import patch

import pytest

from academy.assessment import Lighthouse, LighthouseBank
from academy.completion import LIGHTHOUSE, Completion, Pilot
from academy.completion_demo import Complete, Main, Responses


def HalfCredit(challenge):
    """Change one answer in a two-question module."""

    answers = Responses(challenge)
    first = next(iter(answers))
    answers[first] = (answers[first] + 1) % len(challenge["questions"][0]["options"])
    return answers


def test_LearnerReport():
    """Publish all rules before grading, keep both locales consistent and replay historical decisions."""

    service = Pilot()
    before = service.Decide("learner", 1, course_lang="en")
    en, ru = (service.Describe("learner", before.decision_id, lang) for lang in ("en", "ru"))
    assert not before.eligible and before.percentage == 0
    assert before.missing == ("basics", "signals", "beacon", "drift", "watch")
    assert [item["target"] for item in en["items"]] == [item["target"] for item in ru["items"]]
    assert [item["weight"] for item in en["items"]] == [20, 20, 15, 15, 30]
    assert [item["minimum"] for item in ru["items"]] == [50, 50, 100, 100, 100]
    assert [item["remaining"] for item in ru["items"]] == [3, 3, 3, 3, 2]
    assert "The lost fraction" in en["message"] and "Куда делась дробь?" in ru["message"]
    assert en["threshold"] == ru["threshold"] == 80
    en["items"].clear()
    after = Complete(service, "learner", "ru")
    assert after.eligible and after.percentage == 100 and after.course_lang == "ru"
    assert service.Replay("learner", before.decision_id) == before
    assert service.Describe("learner", after.decision_id, "en")["message"] == "Requirements met."

    assert service.Replay("learner", after.decision_id).course_lang == "ru"

    with pytest.raises(ValueError):
        service.Decide("learner", 1, course_lang="fr")

    for subject, identity in (("other", after.decision_id), ("learner", "invented"), ("", before.decision_id)):
        with pytest.raises(ValueError):
            service.Replay(subject, identity)

    with pytest.raises(ValueError):
        service.Describe("learner", before.decision_id, "de")


def test_PracticeIsSeparate():
    """Unlimited practice retries cannot contribute marks or consume a graded attempt."""

    service = Pilot()
    practice = service.Practice("learner", "basics", "ru")
    key = practice["attempt_id"]
    assert not all(service.Feedback("learner", key, HalfCredit(practice)).values())

    for _ in range(5):
        assert all(service.Feedback("learner", key, Responses(practice)).values())

    with pytest.raises(ValueError):
        service.Submit("learner", key, Responses(practice))

    with pytest.raises(ValueError):
        service.Feedback("other", key, Responses(practice))

    task = service.Start("learner", "basics", "en")

    with pytest.raises(ValueError):
        service.Feedback("learner", task["attempt_id"], Responses(task))

    assert service.Decide("learner", 1, course_lang="en").attempts == (0, 0, 0, 0, 0)


def test_AccessAndOwnership():
    """Check trusted access at issue and submission, while the introductory module stays open."""

    allowed = set()
    service = Completion(Lighthouse(), allowed.__contains__, LIGHTHOUSE)
    open_task = service.Start("guest", "basics", "en")
    assert service.Submit("guest", open_task["attempt_id"], Responses(open_task)) == 1

    for target in ("signals", "beacon", "drift", "watch", "unknown"):
        with pytest.raises(ValueError):
            service.Start("guest", target, "en")

    allowed.update({"guest", "other"})
    test = service.Start("guest", "signals", "ru")
    allowed.remove("guest")

    for subject in ("guest", "other"):
        with pytest.raises(ValueError):
            service.Submit(subject, test["attempt_id"], Responses(test))

    assert service.Decide("guest", 1, course_lang="en").attempts == (1, 0, 0, 0, 0)
    assert service.Decide("other", 1, course_lang="en").percentage == 0


def test_LabsAreMandatory():
    """One missing lab fails even with a passing total and a complete browser snapshot."""

    service = Pilot()

    for target in ("basics", "signals", "beacon", "watch"):
        task = service.Start("learner", target, "ru")
        service.Submit("learner", task["attempt_id"], Responses(task))

    lab = service.Start("learner", "drift", "ru")
    key = lab["attempt_id"]
    expected = Responses(lab)
    lab["samples"]["0"].clear()
    assert Responses(service.Start("learner", "drift", "en")) == expected

    for forged in ({"done": ["drift"]}, {"clicked": 1}, {"passed": True}, {"scored": 1, "total": 1},
                   {"code": "print(42)"}, {"0": expected["0"]}, {"0": True, "1": 1},
                   {"0": float("inf"), "1": 1}, {"0": 0, "1": float("nan")}, [1, 2]):
        with pytest.raises(ValueError):
            service.Submit("learner", key, forged)

    before = service.Decide("learner", 1, course_lang="en")
    assert before.percentage == 85 and before.missing == ("drift",) and not before.eligible
    assert service.Submit("learner", key, expected | {"1": 0}) == Fraction(1, 2)
    assert not service.Decide("learner", 1, course_lang="en").eligible

    with pytest.raises(ValueError):
        service.Submit("learner", key, expected)

    retry = service.Start("learner", "drift", "en")
    service.Submit("learner", retry["attempt_id"], Responses(retry))
    assert service.Decide("learner", 1, course_lang="en").eligible
    assert service.Replay("learner", before.decision_id) == before


def test_IdempotenceAndLimits():
    """One pending attempt survives a locale change and concurrent duplicate submissions."""

    service = Pilot()
    task = service.Start("learner", "basics", "en")
    key = task["attempt_id"]
    assert service.Start("learner", "basics", "ru")["attempt_id"] == key
    answers = Responses(task)

    with ThreadPoolExecutor(max_workers=4) as executor:
        results = [executor.submit(service.Submit, "learner", key, answers) for _ in range(4)]
        assert all(result.result() == 1 for result in results)

    answers.clear()
    assert service.Decide("learner", 1, course_lang="en").attempts[0] == 1

    for _ in range(2):
        retry = service.Start("learner", "basics", "en")
        service.Submit("learner", retry["attempt_id"], HalfCredit(retry))

    with pytest.raises(ValueError, match="No graded"):
        service.Start("learner", "basics", "en")

    current = service.Decide("learner", 1, course_lang="en")
    assert current.best[0] == 1 and current.percentage == 20
    assert current.attempts[0] == 3


def test_RuleRevision():
    """Use the best result and inclusive threshold, then freeze the decision across a stricter publication."""

    service = Pilot()
    pending = service.Start("other", "watch", "en")
    earlier = None

    for revision in (1, 2):
        for rule in LIGHTHOUSE.required:
            task = service.Start("learner", rule.target, "en")
            answers = HalfCredit(task) if rule.target in ("basics", "signals") else Responses(task)
            service.Submit("learner", task["attempt_id"], answers)

        current = service.Decide("learner", revision, course_lang="en")
        assert not current.missing and current.percentage == 80

        if revision == 1:
            assert current.eligible
            earlier = current
            service.Publish(replace(LIGHTHOUSE, revision=2, threshold=81))
            assert service.Decide("learner", 2, course_lang="en").percentage == 0

        else:
            assert not current.eligible
            assert "weighted score" in service.Describe("learner", current.decision_id, "en")["message"]

    assert service.Replay("learner", earlier.decision_id) == earlier

    with pytest.raises(ValueError):
        service.Decide("learner", 1, course_lang="en")

    with pytest.raises(ValueError):
        service.Submit("other", pending["attempt_id"], Responses(pending))


def test_RuleValidation():
    """Reject ambiguous policy revisions and malformed weights, minimums and attempts."""

    service = Pilot()
    first, *rest = LIGHTHOUSE.required

    for change in ({"revision": 1}, {"threshold": True}, {"threshold": 0}, {"course_id": "advanced"},
                   {"assessment_version": 4}, {"content_version": True}, {"required": tuple(rest)},
                   {"required": (replace(first, target="signals"), *rest)},
                   {"required": (replace(first, attempts=False), *rest)},
                   {"required": (replace(first, minimum=101), *rest)},
                   {"required": (replace(first, weight=25), *rest)}):
        with pytest.raises(ValueError):
            service.Publish(replace(LIGHTHOUSE, **({"revision": 2} | change)))

    assert Complete(service, "learner").eligible


def test_AssessmentBinding():
    """A trusted adapter mismatch fails before commitment. A changed grade prevents historical replay."""

    bank = Lighthouse()
    service = Completion(bank, lambda subject: True, LIGHTHOUSE)
    test = service.Start("learner", "basics", "en")
    key = test["attempt_id"]
    answers = Responses(test)
    result = bank.Grade(key, answers)

    for change in ({"course_id": "another"}, {"target": "signals"}, {"kind": "practice"},
                   {"attempt_id": "other"}, {"assessment_version": True}, {"assessment_version": 4},
                   {"total": 0}, {"total": 3}, {"scored": True}, {"scored": 3}, {"eligible": True}):
        with patch.object(bank, "Grade", return_value=result | change), pytest.raises(ValueError):
            service.Submit("learner", key, answers)

    assert service.Decide("learner", 1, course_lang="en").percentage == 0
    service.Submit("learner", key, answers)
    original = service.Decide("learner", 1, course_lang="en")

    with patch.object(bank, "Grade", return_value=result | {"scored": 0}), pytest.raises(ValueError):
        service.Replay("learner", original.decision_id)


def test_UnpublishedEdition():
    """Keep earlier submissions replayable and prevent a newer bank from supplying fresh prompts."""

    bank = Lighthouse()
    service = Completion(bank, lambda subject: True, LIGHTHOUSE)
    original = Complete(service, "learner")
    bank.Publish(LighthouseBank() | {"assessment_version": 4})

    with pytest.raises(ValueError, match="assessment revision"):
        service.Start("learner", "basics", "en")

    with pytest.raises(ValueError, match="practice revision"):
        service.Practice("learner", "signals", "ru")

    assert service.Replay("learner", original.decision_id) == original


def test_DecimalTolerance():
    """Accept rounded thirds and the exact decimal boundary. Reject a result just outside it."""

    service = Pilot()

    with patch("academy.completion.secrets.randbelow", return_value=0):
        lab = service.Start("learner", "drift", "ru")
        same = service.Start("learner", "drift", "en")
        assert lab["tolerance"] == same["tolerance"] == 0.000001
        assert "0,000001" in lab["prompt"] and "0.000001" in same["prompt"]
        assert service.Submit("learner", lab["attempt_id"], {"0": 1.500001, "1": 2.166667}) == 1
        retry = service.Start("learner", "drift", "en")
        assert service.Submit("learner", retry["attempt_id"], {"0": 1.5000011, "1": 2.166667}) == Fraction(1, 2)


@pytest.mark.parametrize(("lang", "message"), (("en", "Requirements met."), ("ru", "Все требования выполнены.")))
def test_OfflineReport(lang, message, capsys):
    """Keep the CLI bilingual and free of private attempts, identities and answer fields."""

    with patch("sys.argv", ["completion_demo", "--lang", lang]):
        Main()

    output = capsys.readouterr().out
    before, after = json.loads(output)
    assert not before["eligible"] and after["eligible"] and after["message"] == message
    assert all(field not in output for field in ("attempt_id", "synthetic", "answer", "decision_id"))
