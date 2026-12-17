"""Exercise Course 0 assessment selection, replay and private grading without any network."""

import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from threading import Barrier

import pytest

from academy.assessment import Assessments, Lighthouse, LighthouseBank, Main

pytestmark = pytest.mark.windows_acceptance


def Correct(service, attempt):
    """Use only the original synthetic fixture to model a complete response."""

    expected = {item["id"]: item["answer"] for item in LighthouseBank()["questions"]}

    return {key: expected[key] for key, _ in service.Replay(attempt).order}


def test_SeedMatrix():
    """Cover both modules for every seed and reproduce exact bilingual contents on a fresh instance."""

    service = Lighthouse()
    fresh = Lighthouse()
    modules = LighthouseBank()["modules"]
    seen = set()

    for seed in range(64):
        attempt = service.Start("final", "watch", seed, granted=True)
        other = fresh.Start("final", "watch", seed, granted=True)
        assert attempt != other
        selected = service.Replay(attempt)
        assert selected == fresh.Replay(other)
        keys = [key for key, _ in selected.order]
        seen.add(tuple(keys))
        assert len(set(keys)) == len(keys) == 2

        for policy in modules.values():
            assert len(set(keys).intersection(policy["pool"])) == policy["final_count"]
            assert not set(keys).intersection(policy["practice"])

        views = []

        for lang in ("en", "ru"):
            public = service.Present(attempt, lang)
            assert public.keys() == {"attempt_id", "kind", "target", "questions"}
            questions = public["questions"]
            assert questions == fresh.Present(other, lang)["questions"]
            assert [item["id"] for item in questions] == keys
            assert all(item.keys() == {"id", "prompt", "options"} for item in questions)
            views.append(questions)

        for english, russian in zip(*views, strict=True):
            assert english["prompt"] != russian["prompt"]
            assert len(english["options"]) == len(russian["options"]) == 3

    assert len(seen) == 8
    assert service.Replay(service.Start("final", "watch", 13, granted=True)).order == (("ten", 1), ("vessel", 1))


def test_ExplicitAccess():
    """An open module test works for a guest regardless of declaration order."""

    bank = LighthouseBank()
    bank["modules"] = dict(reversed(list(bank["modules"].items())))
    service = Assessments(bank)
    attempt = service.Start("module", "basics", 0)
    answers = Correct(service, attempt)
    assert answers.keys() == {"sensor", "ten"}
    assert service.Grade(attempt, answers) == dict(course_id="zero", assessment_version=2, attempt_id=attempt,
                                                  kind="module", target="basics", scored=2, total=2)
    assert service.Start("module", "signals", 0, granted=True)

    for kind, target in (("module", "signals"), ("practice", "signals"), ("final", "watch"),
                         ("final", "basics"), ("module", "watch"), ("preview", "basics")):
        with pytest.raises(ValueError):
            service.Start(kind, target, 0)

    for seed in (True, -1, 2**53, 1.0, "0"):
        with pytest.raises(ValueError):
            service.Start("module", "basics", seed)

    with pytest.raises(ValueError):
        service.Start("module", "signals", 0, granted=1)

    with pytest.raises(ValueError):
        service.Present(attempt, "unknown")

    with pytest.raises(ValueError):
        service.Present("unknown", "en")


def test_PracticeAndGrades():
    """Self-check feedback can repeat. A changed graded response needs a new attempt."""

    service = Lighthouse()
    practice = service.Start("practice", "basics", 0)
    answers = Correct(service, practice)
    assert answers.keys() == {"rate", "gap"}
    incorrect = {key: (choice + 1) % (2 if key == "gap" else 3) for key, choice in answers.items()}
    assert not any(service.Practice(practice, incorrect).values())
    assert all(service.Practice(practice, answers).values())

    with pytest.raises(ValueError):
        service.Grade(practice, answers)

    graded = service.Start("module", "basics", 0)

    with pytest.raises(ValueError):
        service.Practice(graded, Correct(service, graded))

    expected = Correct(service, graded)
    invalid = [{}, answers, list(expected), expected | {"extra": 0}]

    for value in (True, -1, 3, 0.0, "0", None):
        invalid.append(expected | {"sensor": value})

    for response in invalid:
        with pytest.raises(ValueError):
            service.Grade(graded, response)

    changed = expected | {"sensor": (expected["sensor"] + 1) % 3}
    result = service.Grade(graded, changed)
    assert result["scored"] == 1
    assert result == service.Grade(graded, dict(reversed(list(changed.items()))))

    with pytest.raises(ValueError):
        service.Grade(graded, expected)

    retry = service.Start("module", "basics", 0)
    assert service.Grade(retry, expected)["scored"] == 2


def test_ConcurrentSubmission():
    """Only one of two conflicting first submissions can establish the recorded response."""

    service = Lighthouse()
    attempt = service.Start("module", "basics", 37)
    answers = Correct(service, attempt)
    alternative = answers | {"sensor": (answers["sensor"] + 1) % 3}
    barrier = Barrier(2, timeout=10)

    def Submit(response):
        """Synchronize independent callers before scoring the same attempt."""

        barrier.wait()

        try:
            return service.Grade(attempt, response)

        except ValueError as error:
            assert str(error) == "Attempt already submitted"

            return None

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(Submit, [answers, alternative]))

    assert results.count(None) == 1
    winner = 1 - results.index(None)
    assert results[winner]["scored"] == 2 - winner
    assert service.Grade(attempt, [answers, alternative][winner]) == results[winner]


def test_InvalidPublication():
    """Refuse invalid banks before any seed can avoid the invalid item."""

    for invalid in (
        lambda q: q.update(answer=True),
        lambda q: q.update(answer=3),
        lambda q: q.update(answer=-1),
        lambda q: q.update(version=0),
        lambda q: q.pop("version"),
        lambda q: q["prompt"].pop("ru"),
        lambda q: q["options"][0].update(en="  "),
        lambda q: q["options"][0].update(en=q["options"][1]["en"]),
    ):
        bank = LighthouseBank()
        invalid(bank["questions"][-1])

        with pytest.raises(ValueError):
            Assessments(bank)

    for fields in ({"pool": ["sensor"]}, {"pool": ["sensor", "sensor"]}, {"pool": ["sensor", "window"]},
                   {"pool": ["sensor", "rate"]}, {"pool": ["unknown", "sensor"]}, {"test_count": False},
                   {"test_count": 0}, {"final_count": 3}, {"open": "false"}, {"practice": None}):
        bank = LighthouseBank()
        bank["modules"]["basics"].update(fields)

        with pytest.raises(ValueError):
            Assessments(bank)

    for fields in ({"assessment_version": False}, {"modules": {}}, {"questions": None}, {"final": "basics"}):
        with pytest.raises(ValueError):
            Assessments(LighthouseBank() | fields)

    with pytest.raises(ValueError):
        Assessments({})

    bank = LighthouseBank()
    bank["modules"]["basics"]["practice"].pop()

    with pytest.raises(ValueError):
        Assessments(bank)

    bank = LighthouseBank()
    bank["questions"].append(bank["questions"][0])

    with pytest.raises(ValueError):
        Assessments(bank)


def test_PracticeBoundary():
    """Keep feedback items out of graded pools across editions, including after an empty pool."""

    bank = LighthouseBank()
    service = Assessments(bank)
    bank["assessment_version"] = 3
    bank["modules"]["signals"]["practice"] = []
    bank["questions"] = [q for q in bank["questions"] if q["id"] != "windows"]
    service.Publish(bank)

    with pytest.raises(ValueError):
        service.Start("practice", "signals", 8, granted=True)

    next_bank = LighthouseBank()
    next_bank["assessment_version"] = 4
    next_bank["modules"]["signals"].update(practice=["window"], pool=["vessel", "windows"])

    with pytest.raises(ValueError):
        service.Publish(next_bank)


def test_RetainedRevision():
    """Replay the original choices and score even after a question and quota change."""

    bank = LighthouseBank()
    service = Assessments(bank)
    attempt = service.Start("module", "basics", 7)
    view = service.Present(attempt, "ru")
    answers = Correct(service, attempt)
    item = next(item for item in bank["questions"] if item["id"] == "sensor")
    item["options"].insert(0, item["options"].pop())
    item["answer"] = (item["answer"] + 1) % len(item["options"])
    item["prompt"]["ru"] += " (2)"

    with pytest.raises(ValueError):
        service.Publish(bank)

    bank["assessment_version"] = 3

    with pytest.raises(ValueError):
        service.Publish(bank)

    item["version"] = 2
    bank["modules"]["basics"]["final_count"] = 2
    service.Publish(bank)
    assert service.Grade(attempt, answers)["scored"] == 2
    newer = service.Start("module", "basics", 7)
    assert service.Grade(newer, answers)["scored"] == 1
    assert service.Present(attempt, "ru") == view
    view["questions"].clear()
    assert len(service.Present(attempt, "ru")["questions"]) == 2
    updated = service.Start("final", "watch", 7, granted=True)
    order = service.Replay(updated).order
    assert len(order) == 3 and ("sensor", 2) in order

    with pytest.raises(ValueError):
        service.Publish(bank | {"assessment_version": 4, "course_id": "advanced"})

    service._attempts[updated] = replace(service.Replay(updated), order=order[::-1])

    with pytest.raises(ValueError):
        service.Present(updated, "en")

    service._banks.pop(2)

    with pytest.raises(ValueError):
        service.Present(attempt, "en")

    with pytest.raises(ValueError):
        service.Grade(attempt, answers)


def test_DemoProjection(monkeypatch, capsys):
    """Keep the CLI output learner-safe and refuse an ungranted final."""

    monkeypatch.setattr("sys.argv", ["assessment", "--lang", "ru"])
    Main()
    public = json.loads(capsys.readouterr().out)
    assert public["target"] == "basics" and public["kind"] == "module"
    assert all(set(item) == {"id", "prompt", "options"} for item in public["questions"])
    monkeypatch.setattr("sys.argv", ["assessment", "--kind", "final", "--target", "watch"])

    with pytest.raises(SystemExit) as failure:
        Main()

    assert failure.value.code == 2
