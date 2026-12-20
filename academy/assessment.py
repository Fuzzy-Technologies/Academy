"""Reproduce synthetic Course 0 attempts from a private, versioned assessment bank."""

import argparse
import hashlib
import json
import secrets
from dataclasses import dataclass
from pathlib import Path

from .identity import CheckId, UniqueFields

SOURCE = Path(__file__).resolve().parents[1] / "courses" / "zero"
LANGUAGES = {"en", "ru"}


def Encode(value: object) -> bytes:
    """Canonicalize synthetic JSON for immutable revision storage and deterministic draws."""

    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def Localized(text: dict) -> None:
    """Require a complete bilingual string before drawing from this pool."""

    if (not isinstance(text, dict) or text.keys() != LANGUAGES
            or any(not isinstance(item, str) or not item.strip() for item in text.values())):
        raise ValueError("Missing question translation")


def Questions(bank: dict) -> dict[str, dict]:
    """Reject ambiguous IDs, missing versions and unusable answer choices at publication."""

    items = {}

    if not isinstance(bank["questions"], list):
        raise ValueError("Expected question list")

    for item in bank["questions"]:
        if not isinstance(item, dict) or item.keys() != {"id", "version", "prompt", "options", "answer"}:
            raise ValueError("Invalid question")

        key = CheckId(item["id"])

        if key in items or type(item["version"]) is not int or item["version"] < 1:
            raise ValueError("Duplicate or unversioned question")

        Localized(item["prompt"])
        options = item["options"]
        answer = item["answer"]

        if (not isinstance(options, list) or len(options) < 2 or type(answer) is not int
                or not 0 <= answer < len(options)):
            raise ValueError("Invalid answer choice")

        for option in options:
            Localized(option)

        if any(len({value[lang].strip() for value in options}) != len(options) for lang in LANGUAGES):
            raise ValueError("Indistinguishable choices")

        items[key] = item

    return items


def Validate(bank: dict) -> dict[str, dict]:
    """Check all eligible sets so even a seed that avoids broken questions is refused."""

    if not isinstance(bank, dict) or bank.keys() != {"course_id", "assessment_version", "modules", "final", "questions"}:
        raise ValueError("Invalid assessment bank")

    CheckId(bank["course_id"])
    CheckId(bank["final"])
    version = bank["assessment_version"]
    modules = bank["modules"]

    if (type(version) is not int or version < 1 or not isinstance(modules, dict)
            or not modules or bank["final"] in modules):
        raise ValueError("Invalid assessment revision")

    items = Questions(bank)
    eligible: set[str] = set()

    for name, module in modules.items():
        CheckId(name)

        if (not isinstance(module, dict) or module.keys() != {"open", "practice", "pool", "test_count", "final_count"}
                or type(module["open"]) is not bool):
            raise ValueError("Invalid module policy")

        for field in ("practice", "pool"):
            ids = module[field]

            if not isinstance(ids, list):
                raise ValueError("Expected eligible question list")

            for key in ids:
                if CheckId(key) not in items or key in eligible:
                    raise ValueError("Unknown or repeated question in pools")

                eligible.add(key)

        for count in (module["test_count"], module["final_count"]):
            if type(count) is not int or not 1 <= count <= len(module["pool"]):
                raise ValueError("Not enough unique questions for quota")

    if eligible != items.keys():
        raise ValueError("Unassigned question")

    return items


@dataclass(frozen=True)
class Selection:
    """Keep the original private draw, including the algorithm and ordered item revisions."""

    algorithm: int
    assessment_version: int
    digest: str
    kind: str
    target: str
    seed: int
    order: tuple[tuple[str, int], ...]


def Draw(bank: dict, kind: str, target: str, seed: int, granted: bool) -> Selection:
    """Rank candidates by a seeded digest in each module, then interleave the selected items."""

    if type(seed) is not int or not 0 <= seed < 2**53 or type(granted) is not bool:
        raise ValueError("Invalid assessment context")

    modules = bank["modules"]
    final = kind == "final"

    if final:
        if target != bank["final"] or not granted:
            raise ValueError("Final unavailable")

    elif (kind not in ("module", "practice") or CheckId(target) not in modules
          or not (granted or modules[target]["open"])):
        raise ValueError("Module unavailable")

    digest = hashlib.sha256(Encode(bank)).hexdigest()

    def Rank(key: str, phase: str) -> bytes:
        """Generate the same ranking independently of locale and random library versions."""

        return hashlib.sha256(Encode([1, digest, kind, target, seed, phase, key])).digest()

    keys: list[str] = []

    for name in sorted(modules) if final else [target]:
        module = modules[name]

        if kind == "practice":
            keys.extend(module["practice"])

        else:
            count = module["final_count" if final else "test_count"]
            pool = sorted(module["pool"], key=lambda key: Rank(key, "quota"))
            keys.extend(pool[:count])

    if not keys:
        raise ValueError("Empty assessment")

    versions = {item["id"]: item["version"] for item in bank["questions"]}
    order = tuple((key, versions[key]) for key in sorted(keys, key=lambda key: Rank(key, "order")))

    return Selection(1, bank["assessment_version"], digest, kind, target, seed, order)


def CheckAnswers(bank: dict, selected: Selection, answers: dict[str, int]) -> dict[str, bool]:
    """Validate all responses against the trusted selection and compare them locally."""

    items = {item["id"]: item for item in bank["questions"]}

    if (type(answers) is not dict or answers.keys() != {key for key, _ in selected.order}
            or any(type(choice) is not int or not 0 <= choice < len(items[key]["options"])
                   for key, choice in answers.items())):
        raise ValueError("Expected complete choices for the selected questions")

    return {key: items[key]["answer"] == choice for key, choice in answers.items()}


def PracticeIds(bank: dict) -> set[str]:
    """Track questions whose correctness has been exposed via repeatable feedback."""

    return {key for module in bank["modules"].values() for key in module["practice"]}


class Assessments:
    """Hold trusted synthetic revisions, issued attempts and first valid submissions in memory."""

    def __init__(self, bank: dict):
        """Install the first version of a single synthetic course."""

        self._banks: dict[int, bytes] = {}
        self._attempts: dict[str, Selection] = {}
        self._responses: dict[str, bytes] = {}
        self.Publish(bank)

    def Publish(self, bank: dict) -> None:
        """Keep older attempts replayable and bind each question version to its contents."""

        items = Validate(bank)
        version = bank["assessment_version"]
        practice = PracticeIds(bank)

        for prior, data in self._banks.items():
            previous = json.loads(data)

            if version <= prior or previous["course_id"] != bank["course_id"]:
                raise ValueError("Expected a newer revision of the same course")

            prior_practice = PracticeIds(previous)

            for old in previous["questions"]:
                current = items.get(old["id"])

                if current is not None and (old["id"] in practice) != (old["id"] in prior_practice):
                    raise ValueError("Cannot swap graded and practice identities")

                if current is not None and current != old and current["version"] <= old["version"]:
                    raise ValueError("Changed question needs a new revision")

        self._banks[version] = Encode(bank)

    def Start(self, kind: str, target: str, seed: int, *, granted: bool = False) -> str:
        """Take trusted access and seed inputs, then allocate a distinct attempt for this draw."""

        selected = Draw(json.loads(self._banks[max(self._banks)]), kind, target, seed, granted)
        attempt_id = secrets.token_hex(16)
        self._attempts[attempt_id] = selected

        return attempt_id

    def Replay(self, attempt_id: str) -> Selection:
        """Check the exact original selection before any presentation or grading."""

        if not isinstance(attempt_id, str) or attempt_id not in self._attempts:
            raise ValueError("Unknown assessment attempt")

        selected = self._attempts[attempt_id]
        data = self._banks.get(selected.assessment_version)

        if not data or hashlib.sha256(data).hexdigest() != selected.digest:
            raise ValueError("Missing or changed assessment revision")

        if Draw(json.loads(data), selected.kind, selected.target, selected.seed, True) != selected:
            raise ValueError("Different assessment selection")

        return selected

    def Present(self, attempt_id: str, lang: str) -> dict:
        """Return only the requested localized prompts and ordered display choices."""

        if lang not in ("en", "ru"):
            raise ValueError("Unsupported language")

        selected = self.Replay(attempt_id)
        bank = json.loads(self._banks[selected.assessment_version])
        items = {item["id"]: item for item in bank["questions"]}
        questions = [{"id": key, "prompt": items[key]["prompt"][lang],
                      "options": [option[lang] for option in items[key]["options"]]} for key, _ in selected.order]

        return {"attempt_id": attempt_id, "kind": selected.kind, "target": selected.target, "questions": questions}

    def Practice(self, attempt_id: str, answers: dict[str, int]) -> dict[str, bool]:
        """Allow unlimited retries with per-question feedback for practice alone."""

        selected = self.Replay(attempt_id)

        if selected.kind != "practice":
            raise ValueError("Practice feedback unavailable")

        return CheckAnswers(json.loads(self._banks[selected.assessment_version]), selected, answers)

    def Grade(self, attempt_id: str, answers: dict[str, int]) -> dict:
        """Return aggregate private evidence from one graded attempt."""

        selected = self.Replay(attempt_id)

        if selected.kind == "practice" or type(answers) is not dict:
            raise ValueError("Expected a graded attempt and a choice mapping")

        answers = answers.copy()
        bank = json.loads(self._banks[selected.assessment_version])
        correct = CheckAnswers(bank, selected, answers)
        response = Encode(answers)

        if self._responses.setdefault(attempt_id, response) != response:
            raise ValueError("Attempt already submitted")

        return {"course_id": bank["course_id"], "assessment_version": selected.assessment_version,
                "attempt_id": attempt_id, "kind": selected.kind, "target": selected.target,
                "scored": sum(correct.values()), "total": len(correct)}


def NumericOptions(values: list[str]) -> list[dict[str, str]]:
    """Render the synthetic choice equivalents with locale-specific decimal marks."""

    return [{"en": value, "ru": value.replace(".", ",")} for value in values]


def WithLog(prompt: dict, data: dict, guide: bool = False) -> dict:
    """Supply the missing visual evidence to a standalone text-only draw."""

    records = "  ".join(f"{key} = {times}" for key, times in data["records"].items())
    notes = {"en": "Greenwich flashes every 5 s. Eddystone flashes twice per 10 s.",
             "ru": "Greenwich даёт вспышку каждые 5 с. Эддистон даёт пару за 10 с."}
    units = {"en": "s", "ru": "с"}

    return {lang: f"[0, {data['seconds']}) {units[lang]} · {records}. "
            + (notes[lang] + " " if guide else "") + text for lang, text in prompt.items()}


def LighthouseBank() -> dict:
    """Adapt synthetic Course 0 to a private, two-module experiment without changing the pilot."""

    course, exam = (json.loads((SOURCE / name).read_bytes(), object_pairs_hook=UniqueFields)
                    for name in ("course.json", "watch.json"))
    questions = []

    for step in course["steps"]:
        if step["kind"] == "lesson":
            quiz = step["quiz"]
            choices = ([quiz["labels"][key] for key in quiz["options"]] if "labels" in quiz else NumericOptions(quiz["options"]))
            questions.append({"id": quiz["id"], "version": 2, "prompt": WithLog(quiz["question"], step["samples"]),
                              "options": choices, "answer": quiz["options"].index(quiz["correct"])})

    numbers = {"window": ["0.5", "0", "2"], "ten": ["4", "2", "1"]}

    for item in exam["questions"]:
        if item["kind"] == "choice":
            options = list(item["options"].values())
            answer = list(item["options"]).index(item["answer"])

        else:
            values = numbers[item["id"]]
            options = NumericOptions(values)
            answer = values.index(item["answer"])

        prompt = WithLog(item["text"], exam["timeline"], item["id"] == "vessel")
        questions.append({"id": item["id"], "version": 1, "prompt": prompt, "options": options, "answer": answer})

    return {"course_id": course["id"], "assessment_version": course["assessment_version"], "final": "watch", "questions": questions,
            "modules": {
                "basics": {"open": True, "practice": ["rate", "gap"], "pool": ["sensor", "ten"],
                           "test_count": 2, "final_count": 1},
                "signals": {"open": False, "practice": ["windows"], "pool": ["vessel", "window"],
                            "test_count": 2, "final_count": 1},
            }}


def Lighthouse() -> Assessments:
    """Create a fresh in-memory pilot experiment with no checkout or browser dependency."""

    return Assessments(LighthouseBank())


def Main() -> None:
    """Show one learner projection and check that its exact selection replays."""

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kind", choices=("module", "practice", "final"), default="module")
    parser.add_argument("--target", default="basics")
    parser.add_argument("--lang", choices=sorted(LANGUAGES), default="en")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--demo-grant", action="store_true", help="Simulate access in this isolated experiment")
    args = parser.parse_args()
    service = Lighthouse()

    try:
        attempt = service.Start(args.kind, args.target, args.seed, granted=args.demo_grant)
        print(json.dumps(service.Present(attempt, args.lang), ensure_ascii=False, indent=2))

    except ValueError as error:
        parser.error(str(error))


if __name__ == "__main__":
    Main()
