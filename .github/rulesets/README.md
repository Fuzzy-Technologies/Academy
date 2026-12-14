# Branch protection

These JSON files mirror the [repository rules](https://github.com/Fuzzy-Technologies/Academy/settings/rules).
GitHub enforces rules configured in Settings. A JSON edit alone does not change them.

| Branch | Source | Method | Required GitHub Actions check |
| --- | --- | --- | --- |
| develop | feature/* or fix/* from upstream or a fork | Squash | verify |
| master | develop from this repository | Merge commit | verify, up to date |

Both require a PR with resolved conversations, prohibit deletion and force pushes
and have no bypass actors. Zero required approvals allows the sole maintainer to
merge after review. The workflow checks the source branch.

When restoring a repository, check for existing rules before importing each
file. Verify the target, Active status, GitHub Actions check source and both
branches' protected flags. Keep automatic merged-branch cleanup enabled only
with deletion protection on both permanent branches. Never delete fork branches.
