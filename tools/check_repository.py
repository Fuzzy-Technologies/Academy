"""Audit the Git index before commit and the proposed merge in CI."""

import ast
import io
import json
import re
import subprocess
import sys
import tokenize
from pathlib import PurePosixPath

PASCAL = re.compile(r"[A-Z][A-Za-z0-9]*")
VARIABLE = re.compile(r"_?[a-z][a-z0-9_]*|_")
CONSTANT = re.compile(r"[A-Z][A-Z_0-9]*")
CALLBACKS = {"log_message", "do_GET", "do_POST"}
BLOCKED = {".local", "private", "paid", "node_modules", ".terraform", "build", ".venv", ".ipynb_checkpoints"}
SENSITIVE = re.compile(r"(?:^\.env(?:\.|$)|\.tfstate|\.(?:tfvars(?:\.json)?|tfplan|tfbackend|pem|p12|key|db|sqlite3?|zip)$)")


def Route(target: str, source: str, owner: str, repository: str) -> bool:
    """Accept named topic branches from forks and same-repository promotions."""

    if not owner or not repository:
        return False

    if target == "master":
        return source == "develop" and owner == repository

    return target == "develop" and bool(re.fullmatch(r"(?:feature|fix)/[^/\s]\S*", source))


def SpacingIssues(source: str) -> list[str]:
    """Inspect statement starts without matching strings or conditional expressions."""

    lines = source.splitlines()
    issues = []
    first = True

    for token in tokenize.generate_tokens(io.StringIO(source).readline):
        if token.type in (tokenize.COMMENT, tokenize.INDENT, tokenize.DEDENT, tokenize.NL):

            continue

        if first and token.type == tokenize.NAME and token.string in {"else", "continue"}:
            line = token.start[0]

            if line > 1 and lines[line - 2].strip():
                issues.append(f"line {line} needs a blank line before {token.string}")

        first = token.type == tokenize.NEWLINE

    return issues


def PythonIssues(source: str) -> list[str]:
    """Enforce first-party definitions, parameters and ordinary variable bindings."""

    module = ast.parse(source)
    issues = SpacingIssues(source)

    for node in ast.walk(module):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            line = getattr(node, "lineno", 1)

            if not ast.get_docstring(node):
                issues.append(f"line {line} needs a docstring")

            if isinstance(node, ast.Module):

                continue

            name = node.name
            callback = not isinstance(node, ast.ClassDef) and (
                name in CALLBACKS or re.fullmatch(r"__\w+__|pytest_[a-z_]+", name)
            )

            if not callback and not PASCAL.fullmatch(name.removeprefix("test_")):
                issues.append(f"line {line} needs a PascalCase definition")

        if isinstance(node, ast.arg) and not VARIABLE.fullmatch(node.arg):
            issues.append(f"line {node.lineno} needs a snake_case parameter")

        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            if node.id not in CALLBACKS and not VARIABLE.fullmatch(node.id) and not CONSTANT.fullmatch(node.id):
                issues.append(f"line {node.lineno} needs a snake_case variable or an uppercase constant")

    return issues


def CheckFile(name: str, data: bytes) -> list[str]:
    """Reject private file types and paid manifests without printing their contents."""

    path = PurePosixPath(name.lower())

    if path.name in {"provider.json", "operator.json"} or re.search(rb'"tax_id"\s*:\s*"[0-9]{12}"', data):
        return ["provider publication details must stay outside the source tree"]

    if BLOCKED.intersection(path.parts) or SENSITIVE.search(path.name):
        return ["local, generated or sensitive path"]

    if path.name == "course.json":
        course = json.loads(data)

        if not isinstance(course, dict) or course.get("access") not in ("free", "demo"):
            return ["only free and synthetic demo manifests belong here"]

        if course["access"] == "demo" and (name != "courses/zero/course.json" or
                                           course.get("id") != "zero" or course.get("price") != "10.00"):
            return ["unexpected demo ID, path or test amount"]

    if path.suffix == ".ipynb":
        notebook = json.loads(data)

        if name not in ("courses/zero/beacon.ipynb", "courses/zero/drift.ipynb"):
            for cell in notebook["cells"]:
                if cell.get("outputs") or cell.get("id") in {"solution", "hidden"} or cell.get("attachments"):
                    return ["remove notebook outputs, attachments and instructor cells"]

    if path.suffix == ".py":
        return PythonIssues(data.decode("utf-8"))

    return []


def CheckIndex() -> list[str]:
    """Inspect staged bytes, even if an unstaged edit has changed the worktree."""

    errors = []
    entries = subprocess.check_output(["git", "ls-files", "-s", "-z"]).decode().split("\0")
    paths = {entry.split("\t", 1)[1] for entry in entries if entry}

    for entry in filter(None, entries):
        metadata, name = entry.split("\t", 1)
        mode, digest, stage = metadata.split()
        path = PurePosixPath(name)

        if mode not in ("100644", "100755") or stage != "0":
            errors.append(f"{name} must be a regular, resolved file")

            continue

        if path.parts[0] == "courses" and (len(path.parts) != 3 or
                                            f"courses/{path.parts[1]}/course.json" not in paths or
                                            (path.suffix not in (".ipynb", ".json") and not re.fullmatch(
                                                r"[a-z][a-z0-9-]{0,39}-(en|ru)\.md", path.name))):
            errors.append(f"{name} is outside the public course layout")

            continue

        data = subprocess.check_output(["git", "cat-file", "blob", digest])

        try:
            errors.extend(f"{name} — {error}" for error in CheckFile(name, data))

        except (ValueError, KeyError, TypeError, SyntaxError, AttributeError):
            errors.append(f"{name} is malformed")

    return errors


def Main() -> int:
    """Check the contribution route when supplied, then scan the index."""

    if len(sys.argv) > 1 and (len(sys.argv) != 5 or not Route(*sys.argv[1:])):
        print("Use feature/* or fix/* into develop. Only upstream develop may target master.")
        return 1

    errors = CheckIndex()

    for error in errors:
        print(error)

    return int(bool(errors))


if __name__ == "__main__":
    raise SystemExit(Main())
