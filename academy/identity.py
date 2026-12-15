"""Stable public course identifiers, route namespaces and compatibility with earlier builds."""

import re

RESERVED = {"catalog", "preview", "shop", "success", "fail"}


def CheckId(value: str) -> str:
    """Validate path components before using them in output names."""

    if not isinstance(value, str) or not re.fullmatch("[a-z][a-z0-9-]{0,39}", value):
        raise ValueError("Invalid ID")

    return value


def Claim(item: dict, routes: set[str]) -> None:
    """Give each browser route exactly one canonical owner."""

    aliases = item.setdefault("aliases", [])

    if not isinstance(aliases, list):
        raise ValueError("Expected a list of aliases")

    for name in (item["id"], *aliases):
        if CheckId(name) in routes:
            raise ValueError("Duplicate or reserved ID or alias")

        routes.add(name)


def Normalize(course: dict) -> None:
    """Add defaults to a legacy manifest without changing IDs or step order."""

    course.setdefault("aliases", [])

    for field in ("content_version", "assessment_version"):
        version = course.setdefault(field, 1)

        if type(version) is not int or not 1 <= version <= 2**53 - 1:
            raise ValueError(f"Invalid {field}")

    modules = course.setdefault("modules", ["main"])

    if not isinstance(modules, list) or not modules or len({CheckId(key) for key in modules}) != len(modules):
        raise ValueError("Expected distinct module IDs")

    routes: set[str] = set()
    assigned: set[str] = set()

    for step in course["steps"]:
        Claim(step, routes)
        assigned.add(CheckId(step.setdefault("module", "main")))

    if assigned != set(modules):
        raise ValueError("Unknown or empty module")


def CheckRoutes(catalog: list[dict]) -> set[str]:
    """Protect shell routes and the original hyphen-separated draft and progress keys."""

    routes = RESERVED.copy()
    storage: set[str] = set()

    for course in catalog:
        Claim(course, routes)

        for step in course["steps"]:
            key = f"{course['id']}-{step['id']}"

            if key in storage:
                raise ValueError("Ambiguous saved progress ID")

            storage.add(key)

    return routes


def LegacyRequirements(course: dict) -> list[str]:
    """Reduce edition 1/1's policy to public step IDs, or return no evidence."""

    if course.get("content_version", 1) == course.get("assessment_version", 1) == 1:
        if course.get("completion") == "all":
            return sorted(step["id"] for step in course["steps"])

        exams = [step["id"] for step in course["steps"] if step["kind"] == "exam"]

        return exams if course.get("completion") == "exam" and len(exams) == 1 else []

    required = course.get("legacy_required", [])
    ids = {step["id"] for step in course["steps"]}

    if (not isinstance(required, list) or not all(isinstance(key, str) and key in ids for key in required)
            or len(required) != len(set(required))):
        raise ValueError("Invalid original completion requirements")

    return sorted(required)


def CheckUpgrade(previous: dict, candidate: dict) -> None:
    """Check published identities and preserve original completion rules across upgrades."""

    courses = {course["id"]: course for course in candidate["courses"]}

    for old in previous["courses"]:
        slug = old["id"]
        current = courses.get(slug)

        if not current or old["access"] != current["access"]:
            raise ValueError("Missing product or changed access policy")

        if not set(old.get("aliases", [])) <= set(current["aliases"]):
            raise ValueError("Missing course alias")

        for field in ("content_version", "assessment_version"):
            if current[field] < old.get(field, 1):
                raise ValueError(f"Cannot decrease {field}")

        steps = {step["id"]: step for step in current["steps"]}

        for prior in old["steps"]:
            step = steps.get(prior["id"])

            if (not step or step["kind"] != prior["kind"] or step["module"] != prior.get("module", "main")
                    or not set(prior.get("aliases", [])) <= set(step["aliases"])):
                raise ValueError("Missing or incompatible published step")

        if current["assessment_version"] == old.get("assessment_version", 1):
            rules = previous.get("assessment_digests", {}).get(slug)

            if ((rules and rules != candidate["assessment_digests"][slug])
                    or old["completion"] != current["completion"]
                    or previous["exams"][slug] != candidate["exams"][slug]):
                raise ValueError("Changed grading requires a new assessment_version")

        original = LegacyRequirements(old)

        if original:
            if current["legacy_required"] and current["legacy_required"] != original:
                raise ValueError("Conflicting original completion requirements")

            current["legacy_required"] = original
