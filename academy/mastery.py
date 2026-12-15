"""Explore fuzzy mastery on fixed Course 0 fixtures, independently of learner eligibility."""

import argparse
import json
from dataclasses import dataclass
from fractions import Fraction
from importlib.metadata import version
from itertools import product

from fuzzyroutines import (
    ContinuousUniverse,
    FuzzificationPolicy,
    LinguisticScale,
    LinguisticTerm,
    ScalarFuzzySet,
    Triangle,
)

# Keep the two teaching modules. Give final observations a separate branch in the study only.
MODULES: dict[str, dict[str, tuple[str, ...]]] = {
    "basics": {"flash": ("even",), "silence": ("dark",)},
    "signals": {"fractions": ("channel",), "beacon": ("beacon-1", "beacon-2"), "drift": ("drift-1", "drift-2")},
    "final": {"watch": ("units", "shift", "blackout", "radio")},
}
EXERCISES = tuple(item for lessons in MODULES.values() for items in lessons.values() for item in items)
SCENARIOS: dict[str, tuple[int, dict[str, tuple[int, ...]]]] = {
    "balanced": (80, {}),
    "uneven": (100, {"drift-2": (0,)}),
    "retry": (90, {"even": (10, 90, 30)}),
    "missing": (100, {"drift-2": ()}),
    "tie": (75, {}),
}
DOMAIN = ContinuousUniverse(0, 100, leftClosed=True, rightClosed=True)
SCALE = LinguisticScale(tuple(
    LinguisticTerm(name, ScalarFuzzySet(DOMAIN, Triangle(center - 50, center, center + 50)))
    for name, center in (("starting", 0), ("developing", 50), ("confident", 100))
))
TIES = FuzzificationPolicy(tiePolicy="all")
TEXT = {
    "en": {
        "starting": "Starting out", "developing": "Developing", "confident": "Confident",
        "missing": "Missing required observations", "minimum": "Minimum",
        "mean": "Mean", "best": "Best attempt", "latest": "Latest attempt",
        "study": "Course 0 · synthetic observations · descriptive study only",
        "lowest": "Lowest observation", "equal": "All observations equal",
    },
    "ru": {
        "starting": "Начальный уровень", "developing": "Навык формируется", "confident": "Уверенное владение",
        "missing": "Нет обязательных наблюдений", "minimum": "Минимум",
        "mean": "Среднее", "best": "Лучшая попытка", "latest": "Последняя попытка",
        "study": "Курс 0 · синтетические данные · исследовательский профиль",
        "lowest": "Минимальное наблюдение", "equal": "Все наблюдения одинаковы",
    },
}


@dataclass(frozen=True)
class Profile:
    """Keep the original observations and intermediate results for explanation."""

    level: str
    name: str
    rule: str
    value: Fraction | None
    children: tuple["Profile", ...] = ()
    attempts: tuple[int, ...] = ()

    def Observations(self) -> dict[str, int]:
        """Recover each measured exercise independently of compensation higher in the tree."""

        if self.level == "exercise":
            return {} if self.value is None else {self.name: int(self.value)}

        return {key: value for child in self.children for key, value in child.Observations().items()}

    def Describe(self, lang: str) -> dict:
        """Show memberships and every tied label, without inventing a value for missing work."""

        text = TEXT[lang]
        children = [child.Describe(lang) for child in self.children]
        missing = [item for child in children for item in child["missing"]]
        result = dict(level=self.level, id=self.name, rule=self.rule, children=children)

        if self.value is None:
            missing = missing or [self.name]
            reason = text[self.rule] + " · " + text["missing"] + " · " + ", ".join(missing)
            return dict(result, value=None, missing=missing, memberships={}, labels=[], explanation=reason)

        value = float(self.value)
        reading = SCALE.Fuzzify(value, TIES)
        memberships = {item.term.name: float(item.grade) for item in reading.memberships}
        labels = [text[term.name] for term in reading.selectedTerms]
        inputs = self.attempts or tuple(child["value"] for child in children)
        reason = text[self.rule] + " (" + ", ".join(f"{item:g}" for item in inputs) + f") → {value:g}"

        return dict(result, value=value, missing=[], memberships=memberships, labels=labels, explanation=reason)


def Analyze(attempts: dict[str, tuple[int, ...]], aggregation: str, retry: str) -> Profile:
    """Combine exact values one level at a time and propagate every missing requirement."""

    if aggregation not in ("minimum", "mean") or retry not in ("best", "latest"):
        raise ValueError("Unknown comparison policy")

    if attempts.keys() - set(EXERCISES):
        raise ValueError("Unknown exercise")

    def Observe(item: str) -> Profile:
        """Validate one chronological attempt history and keep zero distinct from absence."""

        history = attempts.get(item, ())

        if not isinstance(history, tuple) or any(type(x) is not int or not 0 <= x <= 100 for x in history):
            raise ValueError("Expected integer observations in [0, 100]")

        value = None

        if history:
            value = Fraction(max(history) if retry == "best" else history[-1])

        return Profile("exercise", item, retry, value, attempts=history)

    def Combine(level: str, name: str, children: tuple[Profile, ...]) -> Profile:
        """Count each direct child once under either aggregation rule."""

        values = [child.value for child in children if child.value is not None]
        value = None

        if len(values) == len(children):
            value = min(values) if aggregation == "minimum" else sum(values, Fraction()) / len(values)

        return Profile(level, name, aggregation, value, children)

    modules = []

    for module, lessons in MODULES.items():
        profiles = tuple(Combine("lesson", name, tuple(map(Observe, items))) for name, items in lessons.items())
        modules.append(Combine("module", module, profiles))

    return Combine("course", "zero", tuple(modules))


def Report(scenario: str, lang: str) -> dict:
    """Reproduce all four policies from the same versioned synthetic inputs."""

    baseline, changes = SCENARIOS[scenario]
    inputs = {item: changes.get(item, (baseline,)) for item in EXERCISES}
    comparisons = []

    for aggregation, retry in product(("minimum", "mean"), ("best", "latest")):
        profile = Analyze(inputs, aggregation, retry)
        observed = profile.Observations()
        minimum = min(observed.values(), default=None)
        lowest = [item for item, value in observed.items() if value == minimum]
        comparisons.append(dict(aggregation=aggregation, retry=retry, profile=profile.Describe(lang),
                                minimum_observation=minimum, lowest_exercises=lowest))

    return dict(model_version=1, fixture_version=1, scenario=scenario, lang=lang, course="zero",
                fuzzyroutines=version("fuzzyroutines"), inputs=inputs, comparisons=comparisons)


def Summary(report: dict) -> str:
    """Render the course comparisons with their labels and graded memberships."""

    text = TEXT[report["lang"]]
    lines = [text["study"] + f" · FuzzyRoutines {report['fuzzyroutines']}"]

    for comparison in report["comparisons"]:
        course = comparison["profile"]
        rule = text[comparison["retry"]]
        lines.append(f"{rule} · {course['explanation']}")
        lowest = comparison["lowest_exercises"]

        if lowest and not course["missing"]:
            detail = text["equal"] if len(lowest) == len(EXERCISES) else text["lowest"] + " · " + ", ".join(lowest)
            lines.append(f"  {detail} → {comparison['minimum_observation']}")

        if course["memberships"]:
            grades = [f"{text[name]} {value:.3f}" for name, value in course["memberships"].items()]
            lines.append("  " + " / ".join(course["labels"]) + " · " + " | ".join(grades))

    return "\n".join(lines)


def Main() -> None:
    """Print a deterministic synthetic comparison without reading a learner record."""

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenario", choices=SCENARIOS, default="uneven")
    parser.add_argument("--lang", choices=TEXT, default="en")
    parser.add_argument("--json", action="store_true", help="Include every exercise and intermediate profile")
    args = parser.parse_args()
    report = Report(args.scenario, args.lang)
    print(json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2) if args.json else Summary(report))


if __name__ == "__main__":
    Main()
