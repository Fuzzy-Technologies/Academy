# Academy branch protection

These files are importable GitHub rulesets. Committing JSON does not enable
protection. Keep Academy private. Organization-owned private repositories
require a [supported GitHub plan](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/about-rulesets).

| Destination | Changes | Merge method | Required check |
| --- | --- | --- | --- |
| develop | Feature PRs for integration and demos | Squash | GitHub Actions / verify |
| master | Explicit releases from this repository's develop | Merge commit | GitHub Actions / verify, up to date |

Both rules block force pushes and deletion, require a PR and resolved threads,
and have no bypass actors. As in PriceGenerator, zero mandatory approvals
allows a sole maintainer to merge. The workflow checks the source of a release
PR. No workflow publishes on push or merge.

In [repository rules](https://github.com/Fuzzy-Technologies/Academy/settings/rules),
check for existing rules before using **New ruleset → Import a ruleset**.
Import each JSON file once. Confirm the target branch, active enforcement
and the source of the required check. If a matching rule already exists,
update it in place. Verify that both branches show as protected and that
`verify` reports from the GitHub Actions app. A successful CI run alone
does not enforce merge restrictions.

Keep automatic deletion of merged branches off until develop and master
are protected against deletion. Once protected, enable automatic cleanup of
merged feature branches. Keep both long-lived branches.
