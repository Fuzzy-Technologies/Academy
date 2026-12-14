# Python code style

Use Python 3.13 or later. Use four spaces, UTF-8 and English identifiers,
comments, docstrings and engineering messages. Preserve localized course data
and intentional localization assertions. Group imports by standard library,
third party and local package. Use explicit imports.

| Scope | Form | Example |
| --- | --- | --- |
| Classes, methods, functions | PascalCase | BuildCourse |
| Variables, fields, parameters | snake_case | course_id |
| Constants | UPPER_SNAKE_CASE | MAX_ATTEMPTS |
| Test modules and functions | test_ prefix | test_ExamOnlyCompletion |

Preserve protocol names, dunder methods, SDK parameters, framework callbacks
and external formats. Do not rename a stored field for cosmetic consistency.
Give each module, class, function and method a concise English docstring.
Leave a blank line after the function docstring, between logical phases,
before a new control block following completed work and between independent
branches. Always leave a blank line immediately before a standalone `else:`
or `continue`, including a loop with a single `continue` in its branch.
The index check enforces these separators. Conditional expressions and
examples embedded in strings are unaffected. Separate module definitions
with two blank lines. Prefer clear type hints on public interfaces, pathlib,
context managers and explicit exceptions with their original causes.

Use Ruff for lint and import checks only. Automatic formatting must preserve
the intentional spacing. The index check covers Python definitions, ordinary
bindings and arguments. Review English prose, field naming, protocol
exceptions and semantic layout manually. Use focused tests and synthetic
fixtures. Exercise refusal, rollback, cleanup and repeated requests. Never
retry tests to mask nondeterminism.
