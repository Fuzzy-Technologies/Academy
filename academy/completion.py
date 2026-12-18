"""Course 0 completion decisions from private, replayable synthetic submissions."""

import math
import secrets
from collections.abc import Callable
from dataclasses import dataclass
from fractions import Fraction
from threading import RLock

from .assessment import Assessments, Lighthouse


@dataclass(frozen=True)
class Requirement:
    """One mandatory target with an integer weight, pass percentage and submission limit."""

    target: str
    minimum: int
    weight: int
    attempts: int


@dataclass(frozen=True)
class Policy:
    """A complete rule revision for one edition, independent of practice and mastery."""

    course_id: str
    content_version: int
    assessment_version: int
    revision: int
    threshold: int
    required: tuple[Requirement, ...]


@dataclass(frozen=True)
class Decision:
    """A historical result. Only the trusted replay operation can verify the decision ID."""

    decision_id: str
    course_lang: str
    course_id: str
    content_version: int
    assessment_version: int
    revision: int
    eligible: bool
    missing: tuple[str, ...]
    percentage: Fraction
    best: tuple[Fraction | None, ...]
    attempts: tuple[int, ...]


@dataclass(frozen=True)
class Attempt:
    """Bind one challenge to an authenticated synthetic subject and policy revision."""

    subject: str
    revision: int
    target: str
    samples: tuple[tuple[int, ...], ...]


@dataclass(frozen=True)
class Submission:
    """Keep the original immutable responses alongside their independently computed score."""

    responses: tuple[tuple[str, int | float], ...]
    score: Fraction


LAB_TOLERANCE = Fraction(1, 1_000_000)
LIGHTHOUSE = Policy("zero", 4, 3, 1, 80, (
    Requirement("basics", 50, 20, 3),
    Requirement("signals", 50, 20, 3),
    Requirement("beacon", 100, 15, 3),
    Requirement("drift", 100, 15, 3),
    Requirement("watch", 100, 30, 2),
))
TARGETS = {
    "basics": ("module", "Basics", "Основы"),
    "signals": ("module", "Signals", "Сигналы"),
    "beacon": ("lab", "Sum and mean in Python", "Сумма и среднее в Python"),
    "drift": ("lab", "The lost fraction", "Куда делась дробь?"),
    "watch": ("final", "Which light is which?", "Какой маяк на графике?"),
}


def CheckPolicy(policy: Policy) -> None:
    """Keep the synthetic assessment edition fixed and validate the entire policy before publication."""

    if (type(policy) is not Policy or policy.course_id != "zero" or type(policy.required) is not tuple
            or type(policy.content_version) is not int or policy.content_version != LIGHTHOUSE.content_version
            or type(policy.assessment_version) is not int or policy.assessment_version != LIGHTHOUSE.assessment_version
            or type(policy.revision) is not int or policy.revision < 1
            or type(policy.threshold) is not int or not 1 <= policy.threshold <= 100):
        raise ValueError("Invalid pilot policy")

    for item in policy.required:
        if (type(item) is not Requirement or type(item.target) is not str
                or type(item.attempts) is not int or item.attempts < 1
                or type(item.minimum) is not int or not 1 <= item.minimum <= 100
                or type(item.weight) is not int or not 1 <= item.weight <= 100):
            raise ValueError("Invalid requirement")

    if (len(policy.required) != len(TARGETS) or {item.target for item in policy.required} != TARGETS.keys()
            or sum(item.weight for item in policy.required) != 100):
        raise ValueError("Every graded target must appear once and weights must sum to 100")


def CheckSubject(subject: str) -> None:
    """Require a synthetic subject supplied by a trusted caller, independent of answer fields."""

    if type(subject) is not str or not subject.strip() or len(subject) > 128:
        raise ValueError("Missing subject")


def LabInputs(target: str) -> tuple[tuple[int, ...], ...]:
    """Generate two short mean problems, including a fractional result and a dark interval for drift."""

    count = secrets.randbelow(1000) + 2

    if target == "beacon":
        return ((count - 2, count, count + 2), (count, count + 1))

    return ((0, count, count + 1, 1), (0, count, count + 1, count, count + 2, count))


def Grade(bank: Assessments, policy: Policy, attempt: Attempt, attempt_id: str, answers: dict) -> Fraction:
    """Grade numeric outputs or a bank submission. Reject mismatched or unbounded scores."""

    if attempt.samples:
        if (answers.keys() != {"0", "1"} or any(type(value) not in (int, float)
                or not 0 <= value <= 10000 or not math.isfinite(value) for value in answers.values())):
            raise ValueError("Expected both numeric lab results")

        correct = sum(abs(Fraction(str(answers[str(i)])) - Fraction(sum(row), len(row))) <= LAB_TOLERANCE
                      for i, row in enumerate(attempt.samples))
        return Fraction(correct, len(attempt.samples))

    result = bank.Grade(attempt_id, answers)
    binding = dict(course_id=policy.course_id, assessment_version=policy.assessment_version,
                   attempt_id=attempt_id, kind=TARGETS[attempt.target][0], target=attempt.target)

    if (type(result) is not dict or result.keys() != binding.keys() | {"scored", "total"}
            or type(result["assessment_version"]) is not int
            or any(result[key] != value for key, value in binding.items())
            or type(result["scored"]) is not int or type(result["total"]) is not int
            or not 0 <= result["scored"] <= result["total"] or result["total"] != len(answers)
            or not answers):
        raise ValueError("Unbound or invalid assessment result")

    return Fraction(result["scored"], result["total"])


class Completion:
    """Keep synthetic policy history, attempts and immutable answer records in one private process."""

    def __init__(self, assessments: Assessments, granted: Callable[[str], bool], policy: Policy):
        """Use an independently trusted assessment engine and entitlement lookup."""

        self._bank = assessments
        self._granted = granted
        self._lock = RLock()
        self._rules: dict[int, Policy] = {}
        self._practice: dict[str, tuple[str, str]] = {}
        self._attempts: dict[str, Attempt] = {}
        self._answers: dict[str, Submission] = {}
        self._decisions: dict[str, tuple[str, int, str, tuple[str, ...]]] = {}
        self.Publish(policy)

    def Publish(self, policy: Policy) -> None:
        """Append a policy. Existing attempts and decisions never migrate to a new revision."""

        CheckPolicy(policy)

        with self._lock:
            if policy.revision <= max(self._rules, default=0):
                raise ValueError("A new rule revision is required")

            self._rules[policy.revision] = policy

    def Practice(self, subject: str, target: str, lang: str) -> dict:
        """Repeat an ungraded module self-check without creating a completion attempt."""

        CheckSubject(subject)

        if lang not in ("en", "ru"):
            raise ValueError("Unknown locale")

        with self._lock:
            attempt_id = self._bank.Start("practice", target, secrets.randbits(31), granted=self._granted(subject) is True)

            if self._bank.Replay(attempt_id).assessment_version != self._rules[max(self._rules)].assessment_version:
                raise ValueError("Unexpected practice revision")

            self._practice[attempt_id] = (subject, target)
            return self._bank.Present(attempt_id, lang)

    def Feedback(self, subject: str, attempt_id: str, answers: dict[str, int]) -> dict[str, bool]:
        """Return retryable self-check feedback outside the graded ledger."""

        CheckSubject(subject)

        with self._lock:
            if type(attempt_id) is not str or attempt_id not in self._practice:
                raise ValueError("Unknown practice")

            owner, target = self._practice[attempt_id]

            if owner != subject or target != "basics" and self._granted(subject) is not True:
                raise ValueError("Practice unavailable")

            return self._bank.Practice(attempt_id, answers)

    def Start(self, subject: str, target: str, lang: str) -> dict:
        """Issue or resume the same graded challenge until a complete answer is submitted."""

        CheckSubject(subject)

        if lang not in ("en", "ru") or type(target) is not str or target not in TARGETS:
            raise ValueError("Unknown task or locale")

        with self._lock:
            granted = self._granted(subject) is True

            if target != "basics" and not granted:
                raise ValueError("Course access required")

            revision = max(self._rules)
            kind = TARGETS[target][0]
            ids = [key for key, attempt in self._attempts.items()
                   if (attempt.subject, attempt.revision, attempt.target) == (subject, revision, target)]
            rule = next(item for item in self._rules[revision].required if item.target == target)

            if ids and ids[-1] not in self._answers:
                attempt_id = ids[-1]

            else:
                if len(ids) >= rule.attempts:
                    raise ValueError("No graded attempts left")

                samples = LabInputs(target) if kind == "lab" else ()
                attempt_id = secrets.token_hex(16) if samples else self._bank.Start(
                    kind, target, secrets.randbits(31), granted=granted
                )

                if attempt_id in self._attempts:
                    raise ValueError("Attempt already bound")

                if (not samples and
                        self._bank.Replay(attempt_id).assessment_version != self._rules[revision].assessment_version):
                    raise ValueError("Unexpected assessment revision")

                self._attempts[attempt_id] = Attempt(subject, revision, target, samples)

            challenge = self._attempts[attempt_id]

            if challenge.samples:
                return {"attempt_id": attempt_id, "target": target,
                        "tolerance": float(LAB_TOLERANCE),
                        "prompt": ("Calculate both means. Maximum absolute error is 0.000001." if lang == "en"
                                   else "Вычислите оба средних значения. Допустимая погрешность до 0,000001 включительно."),
                        "samples": {str(i): list(row) for i, row in enumerate(challenge.samples)}}

            return {**self._bank.Present(attempt_id, lang), "attempt_id": attempt_id}

    def Submit(self, subject: str, attempt_id: str, answers: dict) -> Fraction:
        """Commit a complete submission once. A duplicate with the same answers is idempotent."""

        CheckSubject(subject)

        if (type(attempt_id) is not str or type(answers) is not dict
                or any(type(key) is not str or type(value) not in (int, float) for key, value in answers.items())):
            raise ValueError("Expected a structured answer map")

        with self._lock:
            attempt = self._attempts.get(attempt_id)

            if (not attempt or subject != attempt.subject or attempt.revision != max(self._rules)
                    or attempt.target != "basics" and self._granted(subject) is not True):
                raise ValueError("Unknown or unavailable graded attempt")

            record = tuple(sorted(answers.items()))

            if attempt_id in self._answers and self._answers[attempt_id].responses != record:
                raise ValueError("Attempt is already complete")

            score = Grade(self._bank, self._rules[attempt.revision], attempt, attempt_id, dict(record))

            if self._answers.setdefault(attempt_id, Submission(record, score)).score != score:
                raise ValueError("Grading result changed")

            return score

    def Decide(self, subject: str, revision: int, *, course_lang: str) -> Decision:
        """Freeze the active course language and submitted work in the trusted decision."""

        CheckSubject(subject)

        if course_lang not in ("en", "ru"):
            raise ValueError("Unsupported course language")

        with self._lock:
            if type(revision) is not int or revision != max(self._rules):
                raise ValueError("Only current rules can issue a new decision")

            ids = tuple(key for key in self._answers if self._attempts[key].subject == subject
                        and self._attempts[key].revision == revision)
            decision_id = secrets.token_hex(16)
            self._decisions[decision_id] = (subject, revision, course_lang, ids)
            return self.Replay(subject, decision_id)

    def Replay(self, subject: str, decision_id: str) -> Decision:
        """Regrade exactly the original submissions under the original policy in the trusted service."""

        CheckSubject(subject)

        with self._lock:
            if (type(decision_id) is not str or decision_id not in self._decisions
                    or self._decisions[decision_id][0] != subject):
                raise ValueError("Unknown decision")

            _, revision, course_lang, ids = self._decisions[decision_id]
            rules = self._rules[revision]
            scores: dict[str, list[Fraction]] = {item.target: [] for item in rules.required}

            for key in ids:
                attempt = self._attempts[key]

                if (attempt.subject, attempt.revision) != (subject, revision):
                    raise ValueError("Mismatched attempt")

                submitted = self._answers[key]
                score = Grade(self._bank, rules, attempt, key, dict(submitted.responses))

                if score != submitted.score:
                    raise ValueError("Grading result changed")

                scores[attempt.target].append(score)

            best = tuple(max(values, default=None) for values in scores.values())
            counts = tuple(len(values) for values in scores.values())
            missing = tuple(item.target for item, score in zip(rules.required, best)
                            if score is None or score * 100 < item.minimum)
            weighted = sum((item.weight * (score or Fraction()) for item, score in zip(rules.required, best)),
                           start=Fraction())
            return Decision(decision_id, course_lang, rules.course_id, rules.content_version,
                            rules.assessment_version, revision, not missing and weighted >= rules.threshold,
                            missing, weighted, best, counts)

    def Describe(self, subject: str, decision_id: str, lang: str) -> dict:
        """Publish the complete rules and a localized explanation without exposing submitted work."""

        if lang not in ("en", "ru"):
            raise ValueError("Unknown locale")

        decision = self.Replay(subject, decision_id)
        policy = self._rules[decision.revision]
        en = lang == "en"
        items: list[dict] = []

        for rule, score, count in zip(policy.required, decision.best, decision.attempts):
            items.append(dict(target=rule.target, name=TARGETS[rule.target][1 if en else 2], minimum=rule.minimum,
                              weight=rule.weight, limit=rule.attempts, submitted=count, remaining=rule.attempts - count,
                              best=None if score is None else float(score * 100), missing=rule.target in decision.missing))

        missing = [item["name"] for item in items if item["missing"]]

        if missing:
            message = ("Complete or improve " if en else "Выполните или улучшите результат — ") + ", ".join(missing)

        elif not decision.eligible:
            message = ("Improve your weighted score." if en else "Повысьте общий взвешенный балл.")

        else:
            message = "Requirements met." if en else "Все требования выполнены."

        return dict(course_id=policy.course_id, content_version=policy.content_version,
                    assessment_version=policy.assessment_version, revision=policy.revision, items=items,
                    threshold=policy.threshold, lab_tolerance=float(LAB_TOLERANCE),
                    percentage=float(decision.percentage), eligible=decision.eligible, message=message,
                    policy=("Meet every minimum and the weighted threshold. Your best score counts. Practice is unlimited."
                            if en else "Выполните каждый минимум и общий порог. Учитывается лучший результат. "
                            "Тренируйтесь без ограничений."))


def Pilot() -> Completion:
    """Create the offline Course 0 demonstrator with synthetic course access for every test subject."""

    return Completion(Lighthouse(), lambda subject: True, LIGHTHOUSE)
