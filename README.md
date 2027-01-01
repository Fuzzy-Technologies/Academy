# Fuzzy Technologies Academy

![Fuzzy Technologies Academy — Learn, Practice, Explore](assets/FTech-card-Academy.png)

A self-paced course engine with instant feedback, browser-based Python labs
and a final assessment. **Course 0 is the only active pilot.** All exercises,
orders and answer keys in this repository are synthetic. Other catalog cards
are previews. No real courses are being produced or sold during this stage.

[Русский гид](docs/ru.md) · [Course 0 progress](https://github.com/Fuzzy-Technologies/Academy/issues/1) · [Development workflow](DEVELOPMENT_PROTOCOL.md)

## Try The Lighthouse Mix-Up

![A tower and a lightvessel at dusk](web/lumen.svg)

Two lights flash four times in twenty seconds. Find out how sailors tell
them apart by comparing the pauses between flashes. Use Python to check
your averages, then identify the lights on two new charts. Allow about
15 minutes for all six steps.

Use Python 3.13 or later. The first build downloads pinned, checksum-verified
copies of the browser runtime, math and Markdown libraries, and fonts.
Subsequent builds can reuse the runtime cache. Every build also verifies
the pinned company shop catalog and schema from GitHub.

```sh
python -m pip install -r requirements-build.txt
python -m academy.build
python -m academy.serve
```

Open the course in [English](http://127.0.0.1:8000/?lang=en#zero)
or [Russian](http://127.0.0.1:8000/?lang=ru#zero). On Windows, use
`py -3.13` in place of `python`. Read lessons and take quizzes on a phone.
Use a desktop browser for Python. Code runs in an isolated browser worker.

The local simulator lets you decline a test order and try again. Confirming
the simulated RUB 10 order unlocks both labs and the exam. No money changes
hands. A real provider notification is a separate integration test.

Steps open in order by default. A bookmark to a later step takes you to
the first unfinished one. You can revisit completed steps at any time.
Authors can [allow free navigation](docs/authoring.md#lesson-order) per course.

For private course work, use the [local author preview](docs/private-preview.md)
with a separate checkout and temporary simulated orders.

## Return to a course without an account

- **Access**. Free courses need no key. For paid courses and the demo,
  save the key after checkout. On another device choose
  **Restore access** and enter the key. If a session is still active, use
  **Access granted → Replace key** there. This invalidates the old key.
  If you lose the key and all sessions expire, you cannot recover access.
- **Progress**. This browser keeps your completed steps and drafts. Use
  **Transfer progress → Save file** and keep both the `.academy` file and
  its passphrase. Use **Open file** on the other device. Clearing browser
  data without this file and passphrase loses all progress and drafts.
  Importing progress cannot unlock a course or certify completion.

All courses use local progress files. There is no email recovery, mail
delivery service or server sync. If you have an older version with a server
copy, open it there and save a local file before switching. Replace any
missing key while a session is still active.

## How the pilot runs

| Component | Purpose |
| --- | --- |
| Python builder | Produces a public catalog, sanitized notebooks, private test materials and a separate grading configuration |
| Web client | English and Russian, two themes, reduced motion, KaTeX and local Pyodide |
| Loopback server | SQLite, simulated orders, automatic access recovery and exam checks |
| Isolated test deployment | API Gateway, Cloud Functions, YDB Serverless and private Object Storage in the Russian region. Checkout defaults to disabled. The repository contains deployment definitions only |

The current focus is the demo and its engine. Use [the backlog](https://github.com/Fuzzy-Technologies/Academy/issues)
to follow progress. Commercial activation, production hosting and DNS changes
are outside this pilot. GitHub Actions validates changes without deploying them.


## Static builds and learning tools

`python -m academy.preview` assembles an open catalog in `build/pages` for a
dedicated domain at the site root. The build rejects paid sources and exams
that require a grading service. It excludes the test course. The separate
`--demo` option builds `build/demo` with the synthetic lighthouse simulator.
Neither command publishes anything. Run these commands after the main build,
which replaces the entire output tree.

The [Academy mark](web/Fuzzy-Technologies-Academy.png) is the source for
the multi-resolution [site icon](web/favicon.ico). The [shop](docs/shop.md) uses the pinned
company catalog at build time and local WebP previews in the browser. **Open original** links
to existing public artwork in Kazakhstan Object Storage. The browser only
contacts the bucket when the reader follows that link. External stores
handle their own purchases.

After running the local simulator, `python -m academy.admin --lang en` or
`--lang ru` writes an offline summary of order states and exam results under
`.local/`. The report counts attempts, including retries. Keep it private.

## Contributions

Start with the [contribution guide](CONTRIBUTING.md) and
[development protocol](DEVELOPMENT_PROTOCOL.md). Review every change before
the first push. Only synthetic demo fixtures and deliberately public free
materials belong in this repository. Demo answers and test fixtures are
public. Keep real commercial originals, private grading data, account details
and deployment configuration outside GitHub. Application-level access checks
cannot make a committed file confidential.

## Checks

```sh
python -m pip install -r requirements-dev.txt
python -m playwright install chromium --only-shell
python -m compileall -q academy tests
python -m ruff check .
python -m mypy
for file in web/*.js; do node --check "$file"; done
python -m academy.build
python -m academy.package
python tools/check_repository.py
python -m unittest discover -s tools
python -m coverage run --branch -m pytest -q
python -m coverage report --fail-under=80
```

After pytest, open `build/screens/index.html` for 72 captures of the catalog, shop, course overview and six steps.
Upstream application PRs also expose synthetic captures in `academy-screens`
for up to 14 days. Fork runs omit this artifact. The video visits the catalog, overview and free lesson.

See the [author guide](docs/authoring.md), [operations](docs/operations.md)
and [Russian quick start](docs/ru.md). No student or payment data is needed in CI.

## Local demo certificate

Install `playwright==1.56.0` and run `python -m playwright install chromium --only-shell`
before starting the local simulator. Complete all three quizzes, both Python labs and
the exam (4/4). Download the demo certificate from the result or the course overview.
It uses the course language at completion. The simulator retains the print inputs
and checksum only. Verification runs on the original local port.

## Separate assessment experiment

Follow the [local PDF walkthrough](docs/completion-document.md) to issue,
download, verify, replace and revoke a Course 0 sample in the language of
the completed course. Each download renders a shared template with the
original issue details and optional fictional holder label. The registry
stores no PDF files. The demo uses [reproducible assessments](docs/assessment.md) and [submitted work](docs/completion.md).
[Mastery profiles](docs/mastery.md) have no effect on eligibility.
The [document comparison](docs/completion-options.md) explains the limits
of the completion claim. The demo is separate from the hosted course.
