"""Exercise the development contract without a network or repository token."""

import json
import subprocess
import tempfile
import unittest
from contextlib import chdir
from pathlib import Path
from unittest.mock import Mock, call

from check_repository import CheckFile, CheckIndex, PythonIssues, Route
from pr_merge_links import Complete, Links


class WorkflowTests(unittest.TestCase):
    """Cover both the public contribution and trusted maintenance paths."""

    def test_StatementSpacing(self):
        """Check staged statement boundaries, including a loop with an else clause."""

        sample = (
            '"""Example."""\nfor item in items:\n    if item:\n\n        continue\n'
            '\n    else:\n        value = (1 if item\n                 else 2)\n\nelse:\n    pass\n'
            'text = """example\nelse:\n    continue\n"""\n'
        )
        self.assertEqual(PythonIssues(sample), [])

        for statement in ("        continue", "    else:", "else:"):
            gap = "\n\n" + statement
            malformed = sample.replace(gap, "\n" + statement, 1)
            line = sample[:sample.index(gap)].count("\n") + 2
            keyword = statement.strip().rstrip(":")
            self.assertEqual(PythonIssues(malformed), [f"line {line} needs a blank line before {keyword}"])

    def test_BranchFlow(self):
        """Contributors can propose topics while release promotion stays upstream."""

        for owner in ("org/project", "fork/project"):
            for name in ("feature/course", "fix/count"):
                self.assertTrue(Route("develop", name, owner, "org/project"))
                self.assertFalse(Route("master", name, owner, "org/project"))

        self.assertTrue(Route("master", "develop", "org/project", "org/project"))
        self.assertFalse(Route("master", "develop", "fork/project", "org/project"))
        self.assertFalse(Route("develop", "master", "org/project", "org/project"))
        self.assertFalse(Route("develop", "fix/", "org/project", "org/project"))
        self.assertFalse(Route("develop", "feature/name", "", "org/project"))

    def test_ExplicitTasks(self):
        """Ignore quoted, inline, cross-project and hidden references."""

        body = """Refs #1
Closes #21
Implements #22
Fixes #23
Resolves #24
closes #21
> Closes #25
Closes org/other#26
Closes #27 and #28
<!--
Closes #29
-->
~~~md
Closes #30
~~~
```sh
Closes #31
```
    Closes #32"""
        self.assertEqual(Links(body), [21, 22, 23, 24])

    def test_CloseOpenNativeTaskOnly(self):
        """Comment before closing and preserve every non-task."""

        repo = {"full_name": "org/project"}
        pr = dict(merged=True, number=10, merge_commit_sha="abc", head=dict(repo=repo),
                  base=dict(repo=repo, ref="develop"), body="Closes #1\nCloses #2\nFixes #3\nFixes #4\nFixes #5")
        task = {"state": "open", "type": {"name": "Task"}}
        api = Mock(side_effect=[task, {}, {}, dict(task, state="closed"), dict(task, type={"name": "Feature"}),
                                dict(task, pull_request={}), dict(task, type=None)])
        Complete(pr, "org/project", api)
        self.assertEqual(api.call_args_list, [
            call("repos/org/project/issues/1"),
            call("repos/org/project/issues/1/comments", "POST", body="Implemented by #10 in develop at `abc`."),
            call("repos/org/project/issues/1", "PATCH", state="closed", state_reason="completed"),
            *[call(f"repos/org/project/issues/{number}") for number in range(2, 6)],
        ])

    def test_RejectUntrustedEvent(self):
        """Closed, forked, deleted-head and release PRs never modify issues."""

        base = dict(repo={"full_name": "org/repo"}, ref="develop")
        api = Mock()
        Complete({"merged": False}, "org/repo", api)

        for repo in (None, {"full_name": "fork/repo"}):
            Complete(dict(merged=True, base=base, head=dict(repo=repo), body="Fixes #1"), "org/repo", api)

        Complete(dict(merged=True, base=dict(base, ref="master")), "org/repo", api)
        api.assert_not_called()

    def test_StagedBytes(self):
        """An unstaged safe edit cannot hide staged commercial material."""

        with tempfile.TemporaryDirectory() as folder, chdir(folder):
            subprocess.run(["git", "init", "-q"], check=True)
            file = Path("courses/new/course.json")
            file.parent.mkdir(parents=True)
            file.write_text('{"access":"paid"}')
            subprocess.run(["git", "add", "."], check=True)
            file.write_text('{"access":"free"}')
            self.assertTrue(CheckIndex())
            subprocess.run(["git", "add", "."], check=True)
            self.assertEqual(CheckIndex(), [])

    def test_PublicSources(self):
        """Refuse instructor data outside synthetic regression fixtures."""

        for name in (".env", "private/notes", "x.tfstate.backup", "stage.tfvars.json", "export.db", "sign.key"):
            self.assertTrue(CheckFile(name, b""))

        for cell in ({"id": "solution"}, {"outputs": ["out"]}, {"attachments": {"image": "data"}}):
            self.assertTrue(CheckFile("courses/math/x.ipynb", json.dumps({"cells": [cell]}).encode()))

        demo = {"access": "demo", "id": "zero", "price": "10.00"}
        self.assertEqual(CheckFile("courses/zero/course.json", json.dumps(demo).encode()), [])
        self.assertTrue(CheckFile("courses/other/course.json", json.dumps(demo).encode()))
        self.assertTrue(CheckFile("courses/zero/course.json", b'{"access":"paid"}'))

    def test_Naming(self):
        """Retain protocol callbacks and exercise deliberate naming violations."""

        sample = "'Example.'\ndef test_Sample(user_id):\n    'Check.'\n    return user_id\n"
        self.assertEqual(PythonIssues(sample), [])
        self.assertEqual(PythonIssues(sample.replace("test_Sample", "do_GET")), [])

        for before, after in (("user_id", "userId"), ("test_Sample", "test_sample"), ("'Check.'", "pass")):
            self.assertTrue(PythonIssues(sample.replace(before, after)))
