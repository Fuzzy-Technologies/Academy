"""Exercise Course 0 completion with private test fixtures, outside all learner packages."""

import argparse
import json

from .assessment import LighthouseBank
from .completion import LIGHTHOUSE, Completion, Decision, Pilot


def Responses(challenge: dict) -> dict:
    """Supply a synthetic correct submission without executing or accepting code."""

    if "samples" in challenge:
        return {key: sum(row) / len(row) for key, row in challenge["samples"].items()}

    expected = {item["id"]: item["answer"] for item in LighthouseBank()["questions"]}
    return {item["id"]: expected[item["id"]] for item in challenge["questions"]}


def Complete(service: Completion, subject: str, lang: str = "en") -> Decision:
    """Complete every required task via the same structured grading path as a synthetic learner."""

    for item in LIGHTHOUSE.required:
        task = service.Start(subject, item.target, lang)
        service.Submit(subject, task["attempt_id"], Responses(task))

    return service.Decide(subject, LIGHTHOUSE.revision, course_lang=lang)


def Main() -> None:
    """Show the localized policy and missing work before and after the synthetic course."""

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lang", choices=("en", "ru"), default="en")
    args = parser.parse_args()
    service = Pilot()
    subject = "synthetic"
    before = service.Decide(subject, LIGHTHOUSE.revision, course_lang=args.lang)
    after = Complete(service, subject, args.lang)
    reports = [service.Describe(subject, item.decision_id, args.lang) for item in (before, after)]
    print(json.dumps(reports, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    Main()
