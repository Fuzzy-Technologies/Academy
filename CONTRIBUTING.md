# Contributing to Academy

Read the [development protocol](DEVELOPMENT_PROTOCOL.md) and
[Python code style](PYTHON_CODE_STYLE.md). Report bugs with synthetic inputs.
Contact a maintainer privately about a security issue. Do not paste credentials,
learner records, paid content or unredacted logs into GitHub.

Fork the repository. In a clone of your fork, add the upstream remote once.
Maintainers working on the upstream clone can use origin instead.

```sh
git remote add upstream https://github.com/Fuzzy-Technologies/Academy.git
git fetch upstream develop
git switch -c feature/example upstream/develop
git config --local core.hooksPath .githooks
```

Review the hook before enabling it. It checks the index with Python 3.13+
before a commit. Always inspect the staged files, even when the check passes.
No detector can identify confidential prose or credentials in arbitrary text.

```sh
git diff --cached --check
python tools/check_repository.py
python -m unittest discover -s tools -v
python -m pip install ruff==0.14.10
python -m ruff check --select E4,E7,E9,F,I,D1 tools
```

With the application present, use a fresh virtual environment and run the
following additional checks before opening the PR.

```sh
python -m pip install -r requirements-dev.txt
python -m playwright install chromium --only-shell
python -m compileall -q academy tests tools
python -m ruff check .
python -m mypy
node --check web/app.js
node --check web/effects.js
python -m academy.build
python -m academy.package
python -m coverage run --branch -m pytest -q
python -m coverage report --fail-under=80
bash -n infra/export.sh
terraform fmt -diff -check -recursive infra
for directory in infra/bootstrap infra; do
  terraform -chdir="$directory" init -backend=false -lockfile=readonly
  terraform -chdir="$directory" validate
done
```

Push the reviewed topic branch to your fork and open a PR against upstream
develop. Fork runs wait for maintainer approval. Do not add a deployment step,
use private inputs or rely on repository secrets. Keep progress and test
fixtures reproducible without cloud access.
