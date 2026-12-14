# Fuzzy Technologies Academy

Public EN/RU self-study pilot, Course 0. The lighthouse signal is a debugging
course. Do not buy it. Three open lessons lead to two notebook labs and a
four-question exam. A simulated purchase opens both labs and the exam.
The default completion rule requires all six steps. A passed exam alone
leaves unfinished practice visible. No deployment, accounts, real payments
or hosted Python. The loopback server requires Python 3.13+ and its standard
library. The first build fetches SHA-256 pinned distributions of Pyodide, Fira Code,
markdown-it and KaTeX from npm. Later builds can reuse the local cache.

```sh
python -m academy.build
python -m academy.serve
```

Open http://127.0.0.1:8000/ using that exact address. On Windows substitute
`py -3.13` for `python`. Use the simulator controls to approve or decline a
synthetic purchase. The course price of RUB 10 is a test fixture. Save the key
when shown. A valid session can replace it from the access panel. An optional verified recovery email can also restore access.
In the local simulator use learner@example.test and read each one-time code
from the local-only file `.local/latest-code.txt`. No mail is sent.
Without a key, a session or a verified email, automatic recovery is unavailable.

## Static builds and learning tools

`python -m academy.preview` assembles an open catalog in `build/pages` for a
dedicated domain at the site root. The build rejects paid sources and exams
that require a grading service. It excludes the test course. The separate
`--demo` option builds `build/demo` with the synthetic lighthouse simulator.
Neither command publishes anything. Run these commands after the main build,
which replaces the entire output tree.

The [Academy mark](web/Fuzzy-Technologies-Academy.png) is available in PNG
and WebP. The bilingual shop uses local previews and a snapshot of the
[journal catalog](https://github.com/Fuzzy-Technologies/history_math/blob/master/site/_data/publications.json).
Purchases take place on external sites.

Transfer completed steps and Python drafts manually with an encrypted file.
An active server grant can also store a versioned encrypted copy. Recovery
of course access is independent. Keep the passphrase safe.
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
