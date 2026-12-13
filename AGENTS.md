# Academy engineering

Keep one task on a feature branch from develop and open one PR to develop.
Record the actual commands and results in that PR. Keep master for explicit
releases. Never deploy from a PR, publish via Pages, or touch shared folders,
the journal, its buckets, payment settings or DNS.

Use English identifiers, docstrings, commits and canonical docs. Maintain both
EN and RU course strings. Preserve shared IDs across languages. Use Python
3.13+, PascalCase project classes and functions, snake_case variables,
UPPER_CASE constants and test_PascalCase tests. Keep framework-required names.
Separate logical blocks with blank lines. Use Ruff for lint only.

Run the checks in .github/workflows/pilot.yml. Exercise a rejected path for
every access change. Never execute submitted code on the server. Keep
original notebooks, solutions, keys and hidden checks out of student files.
Do not commit generated outputs, live credentials, exports or Terraform state.
