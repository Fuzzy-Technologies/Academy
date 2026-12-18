# Academy engineering

Read [the development protocol](DEVELOPMENT_PROTOCOL.md),
[Python style](PYTHON_CODE_STYLE.md) and [contribution checks](CONTRIBUTING.md).
This repository and its Actions history are public. Use synthetic data only.

Keep one task on a feature branch from develop and open one PR to develop.
Record the actual commands and results in that PR. Keep master for explicit
releases. Never deploy from a PR, publish via Pages, or touch shared folders,
the journal, its buckets, payment settings or DNS.

Use English identifiers, docstrings, commits and canonical docs. Maintain both
EN and RU course strings. Preserve shared IDs across languages. Use Python
3.13+, PascalCase project classes and functions, snake_case variables,
UPPER_CASE constants and test_PascalCase tests. Keep framework-required names.
Separate logical blocks with blank lines. Use Ruff for lint only.

Run the checks in .github/workflows/verify.yml. Exercise a rejected path for
every access change. Never execute submitted code on the server. Keep
original notebooks, solutions, keys and hidden checks out of student files.
Do not commit generated outputs, live credentials, exports or Terraform state.

## Commit identity

For new commits in local and web Codex tasks, use the contributor's authorized
Git name and email. A profile display name or a runner default can differ.
For work explicitly authorized under the identity of `@Tim55667757`, read the
canonical pair from the original Academy commit with
`git show -s --no-mailmap --format='%an <%ae>' f0fc1d41cc146f7f1b80fb6ab29853c92b643024`.
This reference applies only to that contributor. Preserve others' authorship.

Check `git var GIT_AUTHOR_IDENT` and `git var GIT_COMMITTER_IDENT` before
committing. Scope corrections to the checkout or the commit command. Check
`git show -s --no-mailmap --format='%an <%ae> | %cn <%ce>' HEAD` before pushing.
If the identity cannot be verified, ask the contributor privately.

## Branches and releases

- Start feature/* from develop. Submit to develop, resolve review threads,
  verify the checks, then squash. Delete only the merged feature branch.
- Use develop for integration, debugging and isolated demos. Never publish
  a release, a production site or a package from develop or feature branches.
- Reserve master for explicit release PRs from this repository's develop.
  Merge these with a merge commit and retain both long-lived branches.
  Publish only a reviewed release from master. A merge alone is not consent
  to ship. Keep test credentials and paid materials out of public artifacts.

Keep owner-only instructions and merchant onboarding in private chat.
Never add them to Git, issues, pull requests, logs or CI artifacts.
