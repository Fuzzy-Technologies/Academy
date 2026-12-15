# Course 0 completion experiment

Run the offline demonstration from a checkout containing the assessment bank
and completion service. It prints a localized report before and after the
same synthetic learner submits all required work. It needs no database,
network, checkout, certificate service or browser.

```sh
python -m academy.completion_demo --lang en
python -m academy.completion_demo --lang ru
python -m pytest -q tests/test_completion.py
```

## Published pilot policy

Only the synthetic edition of `zero` uses these test values. Content,
assessment and completion rule revisions are all 1. This experiment leaves
the browser pilot and its existing first-completion history unchanged.

| Target | Minimum | Weight | Graded submissions |
| --- | ---: | ---: | ---: |
| Basics module | 50% | 20% | 3 |
| Signals module | 50% | 20% | 3 |
| Beacon lab | 100% | 15% | 3 |
| Drift lab | 100% | 15% | 3 |
| Night watch final | 100% | 30% | 2 |

Every row is mandatory. The best accepted submission in each row counts.
Multiply each fraction correct by its weight and add the results. The total
must reach **80%** and every row must meet its minimum. Decisions use exact
fractions before display rounding. For example, 85% with the drift lab
missing still requires that lab. Practice can be repeated without limit
or penalty and does not count towards graded attempts.

## Evidence and replay

- Create a private `Completion` with the trusted `Lighthouse()` assessment
  bank, a subject-based entitlement lookup and `LIGHTHOUSE` policy. Supply
  the subject from trusted session context. Never let a submission choose
  the subject, course, grade, grant or grading engine. The offline `Pilot()`
  fixture grants synthetic access to everyone for demonstration only.
- Call `Decide(subject, 1, course_lang=lang)` before starting work or after
  each submission. Pass the current course language from the trusted course
  context. The decision retains it for document issuance. Choosing another
  language for `Describe(subject, decision_id, lang)` changes only the
  report. The report lists each minimum,
  weight, remaining submissions, best percentage, missing work, the overall
  threshold and feedback in English or Russian.
- `Practice` and `Feedback` use a separate set of ungraded attempts.
  `Start(subject, target, lang)` starts or resumes one graded challenge.
  The basics test is open. Other graded tasks require a grant at issue
  and submission. A language change keeps the same pending challenge.
- `Submit(subject, attempt_id, answers)` accepts question IDs mapped to
  choice indexes for tests. The private bank computes the result and the
  service checks the course, edition, attempt, kind, target and counts.
  For labs, submit both numeric means under the keys `0` and `1`. Each
  result may differ from its exact mean by at most 0.000001 inclusive.
  This checks numeric work only. It cannot establish authorship or prove
  Python ran. No uploaded program is accepted or executed.
- A complete submission consumes an attempt, including a wrong answer.
  A malformed submission leaves the pending task available. A duplicate
  returns the same score. A different answer requires a new attempt.
  Concurrent calls are serialized within this process.
- `Publish` appends a strictly newer policy for this edition. The new
  revision starts its own evidence history. `Replay(subject, decision_id)`
  regrades the original answer set with the original policy and checks
  the recorded scores. A later retry cannot change an earlier decision.
  Downstream prototypes should invoke that trusted method independently,
  without taking a client-supplied eligibility flag.

The experiment keeps private records in memory for one process lifetime.
Only synthetic data belongs here. It adds no hosted endpoint, identity
provider, permanent learner record, qualification, payment change or
authorization to issue real documents. A verified historical decision
does not determine the current validity of a separately issued document.
