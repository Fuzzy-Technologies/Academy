"""Complete explicitly linked native Tasks after a trusted develop merge."""

import json
import os
import re
import subprocess
from collections.abc import Callable
from pathlib import Path

LINK = re.compile(r"(?:closes|fixes|resolves|implements) #([1-9][0-9]{0,9})", re.IGNORECASE)


def Links(body: str) -> list[int]:
    """Accept standalone same-repository directives outside examples or comments."""

    numbers = set()
    fence = ""
    comment = False

    for line in body.splitlines():
        if fence:
            if re.fullmatch(rf" {{0,3}}{fence[0]}{{{len(fence)},}}\s*", line):
                fence = ""

            continue

        if comment or "<!--" in line:
            comment = "-->" not in line.split("<!--")[-1]

            continue

        marker = re.match(r" {0,3}(`{3,}|~{3,})", line)

        if marker:
            fence = marker[1]

            continue

        match = LINK.fullmatch(line.rstrip())

        if match:
            numbers.add(int(match[1]))

    return sorted(numbers)


def Request(path: str, method: str = "GET", **fields: str) -> dict:
    """Call only the selected GitHub repository through the hosted CLI."""

    command = ["gh", "api", "--method", method, path]

    for key, value in fields.items():
        command.extend(["-f", f"{key}={value}"])

    return json.loads(subprocess.check_output(command))


def Complete(pr: dict, repository: str, request: Callable = Request) -> None:
    """Do not grant untrusted PRs a way to modify repository issues."""

    if (pr.get("merged") is not True or pr["base"]["ref"] != "develop" or
            pr["base"]["repo"]["full_name"] != repository or
            (pr["head"].get("repo") or {}).get("full_name") != repository):
        return

    for number in Links(pr.get("body") or ""):
        path = f"repos/{repository}/issues/{number}"
        issue = request(path)

        if ("pull_request" in issue or issue["state"] != "open" or
                (issue.get("type") or {}).get("name") != "Task"):

            continue

        evidence = f"Implemented by #{pr['number']} in develop at `{pr['merge_commit_sha']}`."
        request(f"{path}/comments", "POST", body=evidence)
        request(path, "PATCH", state="closed", state_reason="completed")


if __name__ == "__main__":
    event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_bytes())
    Complete(event["pull_request"], os.environ["GITHUB_REPOSITORY"])
