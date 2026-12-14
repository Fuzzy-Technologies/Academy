# Fuzzy Technologies Academy

Private EN/RU self-study pilot, Course 0. No deployment, accounts, real payments
or hosted Python. The loopback server requires Python 3.13+ and its standard
library. The first build fetches a SHA-256 pinned Pyodide distribution and Fira Code from
npm. Later builds can reuse the local cache.

```sh
python -m academy.build
python -m academy.serve
```

Open http://127.0.0.1:8000/ using that exact address. On Windows substitute
`py -3.13` for `python`. Use the simulator controls to approve or decline a
synthetic purchase. The course price of RUB 99 is a test fixture. Save the key
when shown. A valid session can replace it from the access panel. If the key
and all sessions are lost there is no automatic recovery.

## Checks

```sh
python -m pip install -r requirements-dev.txt
python -m playwright install chromium --only-shell
python -m compileall -q academy tests
python -m ruff check .
python -m mypy
node --check web/app.js
node --check web/effects.js
python -m academy.build
python -m academy.package
python -m pytest -q
```

After pytest, open `build/screens/index.html` for the three-screen review.
The Actions run also exposes those synthetic captures in `academy-screens`
for 14 days. The video visits only the catalog and free lesson.

See the [author guide](docs/authoring.md), [operations](docs/operations.md)
and [Russian quick start](docs/ru.md). No student or payment data is needed in CI.
