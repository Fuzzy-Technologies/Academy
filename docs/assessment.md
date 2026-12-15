# Reproducible assessments for the synthetic lighthouse course

This local example reads the bilingual lesson quizzes and final questions
from Course 0. It exercises assessment selection independently of the hosted
pilot. No network, order, browser session, course publication or learner
record is required.

## Try it

Run from the repository root with Python 3.13 or later.

```sh
python -m academy.assessment --lang ru
python -m academy.assessment --kind practice --target basics --lang en
python -m academy.assessment --kind final --target watch --seed 13 --demo-grant --lang en
python -m academy.assessment --kind final --target watch --seed 13 --demo-grant --lang ru
python -m pytest -q tests/test_assessment.py
```

The two final draws have distinct attempt IDs. Both present the same ordered
questions, `shift` and `blackout`, in the chosen language. Dropping
`--demo-grant` refuses the final before delivering questions. This local flag
simulates an entitlement. The deployed gateway and the existing four-question
pilot exam are unchanged.

## Experimental policy

The example uses a synthetic module assignment while the full open-module
delivery policy is tracked in #22. It does not expose a new free lesson or
authorize file access. The numeric final questions have synthetic choice
alternatives to exercise the same index-based protocol in both languages.

| Module | Review steps | Access | Practice | Module test | Final quota |
| --- | --- | --- | --- | --- | --- |
| `basics` | `flash`, `silence` | Open | 2 | 2 of 2 | 1 |
| `signals` | `fractions`, `beacon`, `drift` | Simulated grant | 1 | 2 of 2 | 1 |

A module test draws from its graded pool. The `watch` final draws a
positive quota from every declared module. Each question ID belongs to one
pool. A practice ID cannot become graded in a later revision, even if it
disappeared from an intermediate edition.

## Private service boundary

Use `Lighthouse()` to create the in-memory service. Its caller owns
authorization, learner binding, seed generation and attempt limits. Never
accept the simulated grant, seed or a private bank from learner input.
Recheck ownership and access on every operation in a future service adapter.

1. `Start(kind, target, seed, granted=...)` returns a new attempt ID.
   The caller keeps it bound to the correct synthetic subject.
2. `Present(attempt_id, lang)` returns the learner view. Each question
   has an ID, a prompt and an ordered array of localized choices. Send only
   this projection to a learner. Keep the bank, selection and keys private.
3. Submit the full mapping of question IDs to zero-based integer choice
   indices. `Practice(attempt_id, answers)` gives repeatable per-item
   feedback. `Grade(attempt_id, answers)` accepts graded attempts only.
   It returns course ID, assessment revision, attempt ID, kind, target,
   score and total to the trusted completion service. The first valid
   response is binding. Repeating it reproduces the score. Different
   answers require a new attempt.
4. `Publish(bank)` retains prior serialized banks and requires increasing
   assessment versions. Changing wording, choices or the expected response
   also requires increasing the individual question version.

Selection version 1 ranks each candidate by SHA-256 over canonical JSON
containing the algorithm, bank digest, kind, target, seed, phase and question
ID. A second ranking orders the selected items across modules. The seed
is an integer from 0 through 2⁵³ − 1. The bank includes both languages,
module policies and question versions. The chosen language does not affect
the draw.

`Replay(attempt_id)` checks the pinned bank digest and recomputes the
ordered question revisions. A missing bank or changed selection stops both
presentation and grading. Replaying a draw on a fresh instance requires the
same private bank and trusted seed. Individual attempts and submissions
exist only for the lifetime of the instance. This experiment provides no
durable enrollment, hosted grading or qualification claims.
