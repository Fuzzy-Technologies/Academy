# Academy development protocol

This repository is public. Review every proposed file before the first push,
including notebooks, history, screenshots and test data. CI runs after a push.
Never put paid source, non-public assessment keys, private operator notes, live
configuration or personal records here. The lighthouse course is synthetic.

## Planning and acceptance

Track one outcome per milestone Feature. Add native Task sub-issues for
reviewable increments. Use Bug for reproducible defects. Select the milestone,
set Priority and Effort where the organization provides them, and assign an
owner when work begins. Keep backlog work unassigned. Use an English title
describing the observable result. A Task includes scope, exclusions, a positive
case and a failure path. Record compatibility impact for APIs, course IDs,
recovery, access and persisted data. Keep brand styling and EN/RU content
aligned. Never put real learner or operator data in evidence.

## Contributions

1. Sync upstream develop. Create one feature/* or fix/* branch per Task.
   Fork contributors branch from upstream develop too. Keep unrelated work
   out of the PR. Use short imperative English commits.
2. Run the [local checks](CONTRIBUTING.md). Inspect the staged diff and
   the complete PR. Test negative paths, including access denial. For course
   changes exercise both languages, both themes, mobile and desktop.
3. Open a PR into develop. Supply the milestone, owner, relevant PR label,
   compatibility notes and a standalone `Refs #123`. Record the full tested
   SHA, commands, environment, outcomes, skips and sanitized evidence on
   both PR and Task. If a change fails review, fix it on the same branch.
4. Review the final diff, resolve discussions and wait for GitHub Actions
   `verify` on that head. Do not impersonate a second reviewer. Obtain merge
   authorization and squash. Verify the landed commit before closing a Task.
5. For a fully accepted upstream Task, a standalone `Closes #123`,
   `Fixes #123`, `Resolves #123` or `Implements #123` requests post-merge
   completion. The handler acts only on open native Tasks after an upstream
   merge into develop. It records the landed SHA. Plain references, quoted
   examples, Features, PRs and forks do not trigger this handler. Maintainers
   verify and close fork Tasks manually. GitHub removes merged topic
   branches in this repository. Leave the fork and permanent branches alone.

## Verification and release

Pull requests run the policy tests and the application suite on Python 3.13
once application sources are present. Release preparation also tests 3.14.
The minimum combined statement and branch coverage of the application is
80%. Coverage is measured across the package. Lower module coverage must
remain visible in the report. CI installs no cloud credentials and publishes
no site, release or package. Contributor workflows use read-only permissions.
Inspect changes to workflows before approving external runs.

Integrate demos only in isolated, synthetic environments. Promote the same
repository's develop to master through a reviewed release PR using a merge
commit. Include the version, compatibility notes, release checks, rollback
target and any configuration migration. After explicit release authorization,
tag the reviewed master commit as vMAJOR.MINOR.PATCH. Never publish from
a topic branch, develop or a PR. A merged change alone cannot authorize a
release. Never modify production data, DNS or shared resources during tests.
