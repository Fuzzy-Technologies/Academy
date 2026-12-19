"""Stable public course identifiers, route namespaces and compatibility with earlier builds."""

import re
from copy import deepcopy

RESERVED = {"catalog", "preview", "shop", "success", "fail"}
COURSE_IDENTITY = {"content_version", "assessment_version", "aliases", "modules", "legacy_required"}
STEP_IDENTITY = {"module", "aliases"}


def UniqueFields(pairs: list[tuple]) -> dict:
    """Reject duplicate fields, including nested operation names."""

    record = dict(pairs)

    if len(record) != len(pairs):
        raise ValueError("Duplicate JSON field")

    return record


def CheckId(value: object) -> str:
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

    if course.get("navigation", "sequential") not in ("sequential", "free"):
        raise ValueError("Invalid course navigation")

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

    if "open_modules" in course:
        opened = course["open_modules"]

        if (not isinstance(opened, list) or not opened
                or len({CheckId(key) for key in opened}) != len(opened)
                or not set(opened) <= assigned or course["steps"][0]["module"] not in opened
                or (course["access"] == "free") != (set(opened) == assigned)):
            raise ValueError("Invalid open module policy")


def IsOpen(course: dict, step: dict) -> bool:
    """Keep legacy samples stable and use module membership for explicit policies."""

    if course["access"] == "free":
        return True

    if "open_modules" in course:
        return step["module"] in course["open_modules"]

    return step["kind"] == "lesson" and (
        course["access"] == "demo" or step["id"] == course["steps"][0]["id"]
    )


def OpenExams(courses: list[dict]) -> dict[str, set[str]]:
    """List public exam prompts, retaining empty entries for legacy free courses."""

    result = {}

    for course in courses:
        exams = {s["id"] for s in course["steps"] if s["kind"] == "exam" and IsOpen(course, s)}

        if exams or course["access"] == "free":
            result[course["id"]] = exams

    return result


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


def CheckPublishedCourse(course: dict, versioned: bool) -> None:
    """Require the complete published shape before applying any legacy defaults."""

    fields = {"id", "access", "price", "label", "title", "intro", "steps", "completion", "listed", "topic", "cover"}

    if versioned:
        fields.update(COURSE_IDENTITY)

        if "open_modules" in course:
            fields.add("open_modules")

    if (set(course) - {"overview", "conditions", "navigation"} != fields or course["access"] not in ("free", "demo", "paid")
            or course["completion"] not in ("all", "exam") or type(course["listed"]) is not bool
            or course["steps"][0].get("kind") != "lesson"):
        raise ValueError("Incomplete or inconsistent published course")

    if any("id" not in step or (versioned and not STEP_IDENTITY <= step.keys()) for step in course["steps"]):
        raise ValueError("Incomplete published step identity")

    if "open_modules" in course and not isinstance(course["open_modules"], list):
        raise ValueError("Invalid open module policy")

    for step in course["steps"]:
        fields = {"id", "kind", "title", "minutes"}

        if versioned:
            fields.update(STEP_IDENTITY)

        kind = step.get("kind")

        if kind == "lesson" and IsOpen(course, step):
            fields.update(("text", "quiz", "formula", "samples"))

        elif kind in ("lesson", "lab"):
            fields.add("has_chart")

        elif kind == "exam":
            if "overview" in course:
                fields.add("pass_mark")

        else:
            raise ValueError("Unknown published step")

        if set(step) - {"summary"} != fields:
            raise ValueError("Incomplete or inconsistent published step")

    Normalize(course)

    if (course["completion"] == "exam" and sum(step["kind"] == "exam" for step in course["steps"]) != 1
            or versioned and course["legacy_required"] != LegacyRequirements(course)):
        raise ValueError("Invalid original completion requirements")


def CheckManifest(config: dict, *, baseline: bool) -> None:
    """Validate identities and grading evidence before comparing or restoring a publication."""

    fields = {"courses", "exams", "open_exams"}

    if not isinstance(config, dict) or set(config) - {"assessment_digests"} != fields:
        raise ValueError("Unexpected server manifest fields")

    courses = config["courses"]
    versioned = "assessment_digests" in config

    if (not isinstance(courses, list) or not courses or not isinstance(config["exams"], dict)
            or not isinstance(config["open_exams"], dict)):
        raise ValueError("Invalid server manifest")

    # Normalize only a private copy. Adding defaults to an old publication must not change its catalog.
    courses = deepcopy(courses)

    for course in courses:
        if (not isinstance(course, dict) or "assessment_digests" in course
                or not isinstance(course.get("steps"), list) or not course["steps"]
                or not all(isinstance(step, dict) for step in course["steps"])):
            raise ValueError("Invalid published course")

        slug = CheckId(course.get("id"))

        if not versioned and (COURSE_IDENTITY.intersection(course)
                              or any(STEP_IDENTITY.intersection(step) for step in course["steps"])):
            raise ValueError("Missing course assessment digests")

        if baseline or versioned:
            CheckPublishedCourse(course, versioned)
            exams = {step["id"] for step in course["steps"] if step["kind"] == "exam"}
            keys = config["exams"].get(slug)
            prompts = config["open_exams"].get(slug, {})

            if (not isinstance(keys, dict) or set(keys) != exams or not isinstance(prompts, dict)
                    or set(prompts) != OpenExams([course]).get(slug, set())):
                raise ValueError("Missing or unexpected exam keys")

    CheckRoutes(courses)
    products = {course["id"] for course in courses}

    if (set(config["exams"]) != products
            or set(config["open_exams"]) != set(OpenExams(courses))):
        raise ValueError("Mismatched public and private catalogs")

    if versioned:
        digests = config["assessment_digests"]

        if (not isinstance(digests, dict) or set(digests) != products
                or any(not isinstance(value, str) or not re.fullmatch("[0-9a-f]{64}", value)
                       for value in digests.values())):
            raise ValueError("Invalid course assessment digests")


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

            if prior["kind"] == "lesson" and ("text" in step) != ("text" in prior):
                raise ValueError("Cannot change published lesson visibility")

            if IsOpen(old, prior) != IsOpen(current, step):
                raise ValueError("Cannot change published step visibility")

        if current["assessment_version"] == old.get("assessment_version", 1):
            rules = previous["assessment_digests"][slug] if "assessment_digests" in previous else None

            if ((rules is not None and rules != candidate["assessment_digests"][slug])
                    or old["completion"] != current["completion"]
                    or previous["exams"][slug] != candidate["exams"][slug]):
                raise ValueError("Changed grading requires a new assessment_version")

        original = LegacyRequirements(old)

        if original:
            if current["legacy_required"] and current["legacy_required"] != original:
                raise ValueError("Conflicting original completion requirements")

            current["legacy_required"] = original
