"""Exercise the synthetic fuzzy comparison without a database, learner API or grading policy."""

import json
import subprocess
import sys
from fractions import Fraction
from itertools import product
from pathlib import Path

import pytest

from academy.mastery import EXERCISES, MODULES, SCENARIOS, Analyze, Main, Profile, Report, Summary

ROOT = Path(__file__).resolve().parents[1]


def test_ObservationContract():
    """Keep the experimental grouping tied to the six pilot steps and eleven exercise slots."""

    source = ROOT / "courses/zero"
    pilot = json.loads((source / "course.json").read_bytes())
    slots = {name: items for lessons in MODULES.values() for name, items in lessons.items()}
    assert pilot["id"] == "zero" and list(slots) == [step["id"] for step in pilot["steps"]]
    assert len(EXERCISES) == len(set(EXERCISES)) == 11

    for step in pilot["steps"]:
        name = step["id"]

        if step["kind"] == "lesson":
            assert slots[name] == (step["quiz"]["id"],)

            continue

        data = json.loads((source / f"{name}.json").read_bytes())

        if step["kind"] == "lab":
            assert len(data["examples"]) == len(slots[name])

        else:
            assert tuple(question["id"] for question in data["questions"]) == slots[name]


@pytest.mark.parametrize("aggregation,retry", list(product(("minimum", "mean"), ("best", "latest"))))
def test_MonotoneGrid(aggregation, retry):
    """Increasing either attempt cannot decrease any coordinate in the hierarchy."""

    def Values(node):
        """Walk the entire profile in stable parent-first order."""

        yield node.value

        for child in node.children:
            yield from Values(child)

    grid = range(0, 101, 25)

    for baseline, exercise in product((0, 50, 100), EXERCISES):
        inputs = dict.fromkeys(EXERCISES, (baseline,))
        results = {}

        for first, last in product(grid, repeat=2):
            inputs[exercise] = (first, last)
            values = list(Values(Analyze(inputs, aggregation, retry)))
            assert len(values) == 1 + 3 + 6 + 11
            results[first, last] = values

            for prior in ((first - 25, last), (first, last - 25)):
                if prior in results:
                    assert all(before <= after for before, after in zip(results[prior], values, strict=True))


def test_ScaleGrid():
    """Compare every integer coordinate with an independent analytical oracle, including both ties."""

    for value in range(101):
        node = Profile("exercise", "even", "best", Fraction(value), attempts=(value,))
        report = node.Describe("en")
        expected = [max(0, 50 - value) / 50, min(value, 100 - value) / 50, max(0, value - 50) / 50]
        assert list(report["memberships"].values()) == pytest.approx(expected)
        assert len(report["labels"]) == (2 if value in (25, 75) else 1)


def test_CompensationAndRetakes():
    """Expose the cost of compensation and the difference between latest and strongest evidence."""

    uneven = Report("uneven", "en")["comparisons"]
    assert uneven[0]["profile"]["value"] == 0
    assert all(item["minimum_observation"] == 0 and item["lowest_exercises"] == ["drift-2"] for item in uneven)
    mean = uneven[2]["profile"]
    assert mean["value"] == pytest.approx(850 / 9)
    assert mean["children"][1]["children"][2]["value"] == 50
    assert not mean["missing"]
    retry = Report("retry", "en")
    assert [entry["profile"]["value"] for entry in retry["comparisons"]] == [90, 30, 90, 80]
    assert retry["comparisons"][3]["lowest_exercises"] == ["even"]
    basics = retry["comparisons"][0]["profile"]["children"][0]
    exercise = basics["children"][0]["children"][0]
    assert "Best attempt (10, 90, 30)" in exercise["explanation"]


@pytest.mark.parametrize("exercise", EXERCISES)
def test_MissingObservation(exercise):
    """An absent key and an empty history block their ancestors even with full evidence elsewhere."""

    inputs = {item: (100,) for item in EXERCISES if item != exercise}

    for aggregation, retry in product(("minimum", "mean"), ("best", "latest")):
        profile = Analyze(inputs, aggregation, retry)
        assert profile == Analyze({**inputs, exercise: ()}, aggregation, retry)
        node = profile.Describe("ru")

        for level in ("course", "module", "lesson", "exercise"):
            assert node["level"] == level and node["missing"] == [exercise]
            assert node["value"] is None and not node["memberships"] and not node["labels"]
            assert exercise in node["explanation"]

            if level != "exercise":
                node, = [child for child in node["children"] if child["missing"]]


@pytest.mark.parametrize("history", [(True,), (1.5,), (None,), (-1,), (101,), ("90",), [0]])
def test_BadObservation(history):
    """Reject invalid observations even when they would be discarded by retry selection."""

    with pytest.raises(ValueError):
        Analyze({"dark": history}, "mean", "best")


def test_InvalidPolicy():
    """Reject unknown fields or invented rules before computing a result."""

    for inputs, aggregation, retry in (({"extra": (1,)}, "mean", "best"), ({}, "sum", "best"), ({}, "mean", "all")):
        with pytest.raises(ValueError):
            Analyze(inputs, aggregation, retry)


@pytest.mark.parametrize("scenario", SCENARIOS)
def test_LanguageParity(scenario):
    """The locale affects labels and explanations only."""

    english, russian = (Report(scenario, lang) for lang in ("en", "ru"))
    assert english["inputs"] == russian["inputs"]
    assert "Course 0" in Summary(english) and "Курс 0" in Summary(russian)

    for left, right in zip(english["comparisons"], russian["comparisons"], strict=True):
        a, b = left["profile"], right["profile"]
        assert a["memberships"] == b["memberships"] and a["value"] == b["value"]
        assert a["explanation"] != b["explanation"]

        if scenario == "tie":
            assert b["labels"] == ["Навык формируется", "Уверенное владение"]


def test_ResearchCli(monkeypatch, capsys):
    """Keep the CLI limited to fixed scenarios and reject attempts to load learner evidence."""

    monkeypatch.setattr(sys, "argv", ["mastery"])
    Main()
    assert "Lowest observation · drift-2 → 0" in capsys.readouterr().out
    monkeypatch.setattr(sys, "argv", ["mastery", "--json", "--scenario", "tie"])
    Main()
    assert json.loads(capsys.readouterr().out)["scenario"] == "tie"
    monkeypatch.setattr(sys, "argv", ["mastery", "--scenario", "input.json"])

    with pytest.raises(SystemExit) as failure:
        Main()

    assert failure.value.code == 2


def test_Replay():
    """Require byte-identical complete evidence in fresh Python processes."""

    command = [sys.executable, "-X", "utf8", "-m", "academy.mastery", "--scenario", "retry", "--lang", "ru"]
    assert "Лучшая попытка" in subprocess.check_output(command, cwd=ROOT, encoding="utf-8")
    command.append("--json")
    first = subprocess.check_output(command, cwd=ROOT)
    assert first == subprocess.check_output(command, cwd=ROOT)
    document = json.loads(first)
    assert document["model_version"] == document["fixture_version"] == 1
    assert document["fuzzyroutines"] == "2.1.0"
    assert document["inputs"]["even"] == [10, 90, 30]
    assert document["comparisons"][0]["profile"]["value"] == 90
