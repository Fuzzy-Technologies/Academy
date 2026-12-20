# Academy test stage

The selected region is Russia (`ru-central1`). These instructions describe
a test deployment. CI validates only. Never deploy from a pull request.
Leave the journal, DNS and production payments untouched. Use the gateway test hostname. Keep static previews separate from checkout.
The GitHub repository hosts the code and CI. It does not host the commercial service.

## Trust boundaries

- The HTTPS gateway serves an exact static file list through a read-only
  identity. Free notebooks are sanitized during the build and served
  from that list. Paid files are sent only to a separate private bucket with
  [default KMS encryption](https://yandex.cloud/ru/docs/storage/operations/buckets/encrypt).
  Only the API reader receives decryption access among runtime identities.
  The deployment principal needs KMS encryption and object upload permissions.
  The gateway can invoke two private functions, the preview authorizer
  and the API. Only the API has an execution identity. The API
  identity can read only the dedicated paid bucket and test secret. Its YDB
  IAM role is connect/describe only. The table owner must also grant read,
  write and row deletion on `records` to that identity via table ACLs and verify all three.
  This step is deliberately separate from provisioning. Do not grant folder
  editor just to make a database call succeed.
- Python 3.14 is a supported [Functions runtime](https://yandex.cloud/ru/docs/functions/concepts/runtime/).
  The function validates the entitlement before reading its read-only
  [Object Storage mount](https://yandex.cloud/en/docs/functions/concepts/mounting).
  A course ID survives file replacement. A refunded order cannot be reactivated
  by replaying a confirmation. Revoke stops subsequent issuance. Downloaded
  files and previously displayed data remain available to their recipients.
- Browser drafts, attempts and completion indicators are local conveniences.
  The API receives structured exam answers, returns score, threshold and
  review topics, and stores aggregate counters for attempts, passes and
  misses per question. There is no individual score log. Code runs inside
  an isolated browser worker. Learners can export their completed steps
  and drafts to an encrypted local file. The file and its passphrase stay
  on the device. Importing the file never grants access.
- Purchase records include invoice, course, amount, mode, state, recovery
  digest and sessions with expiry. Rights follow the current order state.
  HTTPS cookies are host-only, HttpOnly, SameSite=Lax and Secure. The loopback
  development cookie works over local HTTP. Tokens have 32 random bytes.
  Copy the key once. An active session can replace it. Rotation and
  revocation remove the old key index and invalidate any old challenges.
  Without the key or a live session, access cannot be recovered.
- Before upgrading an older installation, have learners use the previous
  client to download any desired encrypted progress and replace missing
  keys. The new API cannot read or write those packets or recover by email.
  Existing data is not purged by this change. Remove the obsolete
  `recovery_sender` input from local configuration before planning.
- A valid recovery key can open five new sessions in a 60-second window.
  The counter stays with the purchase across key rotation. Revocation
  clears it and invalidates access. Incorrect keys never consume its
  allowance or create records. Existing sessions keep working. No IP
  address or device fingerprint is needed.
- Sessions expire after 30 days even when the database is idle. Access
  checks enforce expiry independently of cleanup. Course status reads
  reclaim up to 32 temporary records per request across key ranges for
  sessions, legacy challenges and rate limits. A full pass pauses for one minute
  before the next one starts. For idle databases, run
  `python -m academy.maintenance cleanup` against the local pilot or add
  `--ydb` before `cleanup` on an authorized isolated database. Each page
  commits separately. These operations leave orders, recovery keys,
  legacy bindings and historical packets intact. There is no background job.
  Review traffic controls and monitoring before any live use.
- This isolated test disables both gateway and function logging. It does
  not create a [Cloud Logging group](https://yandex.cloud/ru/docs/logging/migration-to-monium)
  or enable a paid replacement. Confirm delivery using the signed notification
  acknowledgment, provider test status, the matching order and restricted
  file access. If any evidence is missing, stop and reconcile that same order.
  Keep URLs, request bodies, signatures, cookies, keys, learner input and
  provider details out of diagnostics. Review monitoring before any live use.
- Serve heavy public illustrations from the existing Kazakhstan object store.
  Keep small previews local. An explicit link opens a reviewed, content-addressed
  original with no referrer. Never put private course files, learner certificates,
  keys, progress, order records or application backups there. The Academy build
  and runtime need no credentials for that store.

## Course 0 delivery acceptance

Use the accepted server build as the reference. Keep its public files,
private materials and server configuration together. The static practice
export has no access boundary and cannot serve as this reference.

```sh
python -m academy.build
python -m academy.package
python -m unittest discover -s tests -p test_delivery.py -v
```

These tests use a temporary loopback store. They check every public route
and the 13 restricted files with checkout disabled. With the local simulator
they verify denial before and during a purchase, exact delivery to the buyer,
denial to a fresh client and denial after revocation.

The delivery check requires an approved gateway. It verifies the HTTPS
origin against an independently pinned gateway hostname before sending
the temporary preview header. Both values and the pass stay private.
The check uses the exact server build without a learner session.
For each pinned HTTPS response it discards a single host-matched, secure
gateway cookie if present. Any other cookie, including a second header,
stops the check. No response cookies are sent back to the gateway.
It checks the status first and stops unless checkout is
disabled. It compares all public bytes and media types, including the root
alias, and requires non-cacheable HTTP 403 responses for all restricted
files. It never follows redirects, creates an order or supplies learner
or cloud credentials.
Record only the revision and aggregate result. A local pass cannot establish
hosted delivery. This check also does not verify bucket permissions, an
authenticated hosted grant or provider notifications.

## Validation boundary

Pull requests only validate the configuration with both backends disabled.
They do not provision resources, read cloud state, upload private artifacts
or use cloud identities. Keep all live parameters and operator procedures
outside the repository. Never attach credentials or raw logs to a PR.
The synthetic demo is independent of every cloud environment.

Both roots require an explicit `academy_cloud_id`. They read the cloud by
ID and require the exact name `academy-test`. Bootstrap checks the cloud
before requesting a folder. A newly created folder can only be verified
after it receives an ID. Bootstrap reads it back before the state bucket
or secret container can be created. It rejects a renamed or moved folder.
The stage root checks the supplied folder ID, exact name `academy`,
active status and actual parent cloud before provisioning the workload.
A matching folder name in a different cloud fails the check.
Existing installations must retain the folder ID during the rename.
Bootstrap refuses to rename or move an existing folder automatically.

The [backend example](../infra/backend.hcl.example) enables
[S3 lock files](https://developer.hashicorp.com/terraform/language/backend/s3#state-locking).
Before using a remote backend, verify
[conditional creation](https://yandex.cloud/en/docs/storage/s3/api-ref/object/upload)
on a disposable key in the selected versioned bucket. Two contenders
using `If-None-Match: *` must produce exactly one successful write.
Verify that the winner can read and release its lock, then acquire it
again. Stop if any check fails. Version history supports recovery but
does not serialize writers. Offline validation cannot prove these checks.

Run `python -m academy.build` and `python -m academy.package` together before
validating the stage. Packaging writes `build/gateway.json` next to the two
function packages, outside both content trees. It lists exact HTTP methods and paths.
Only the synthetic Course 0 has checkout routes. Free courses retain status
and exam submission. Restricted files use individual GET routes through the
function. The local simulator stays on loopback. The gateway excludes mail and
server progress operations, including when given a stale route list. The public object check
rejects reserved API and practice paths, private build metadata, the
preview script and filenames present anywhere in the paid tree. Keep
the delivery inventory check as well. A filename check cannot detect
a renamed copy of a private document.

After backend-free initialization, run `terraform test` in each root.
The scope suites use a mock provider and plan-only runs with synthetic
metadata. They cover incorrect names, missing IDs, a folder in another
cloud, an inactive folder and an invalid state bucket. No test creates
a real folder or exercises its post-creation read. The traffic suite checks
the gateway and both profiles with checkout disabled and enabled. It
rejects missing profiles, broad source ranges, invalid windows, missing
preview authorization and a shared digest for preview and checkout.

Only initial creation uses the placeholder origin and an empty gateway
ID. Checkout stays disabled. Neither this step nor a configured preview
reads merchant secret metadata. A configured origin requires the approved
`stage_gateway_id` and the exact HTTPS origin derived from `test_domain`.
The gateway suite checks that the active gateway resolved by name in the
verified folder matches both the supplied ID and the resource in state.
The ID must already be known during planning. Stop if a new or replacement
gateway would be required. No custom domain, path, port or trailing slash
is supported. During test checkout a browser return through `/success` or
`/fail` redirects to the application. Only a
verified form POST to `/api/result` confirms the pending order. This endpoint
does not need a browser session.

Use `python -m pytest -q tests/test_authorizer.py tests/test_cloud.py tests/test_delivery.py`
for the offline checks. They verify the preview interval and header,
gateway pinning, disabled state, signed notification, order transition and
restricted read with synthetic records. They cannot verify the deployed gateway,
identity bindings or merchant delivery. Check each separately before claiming
an external result. Keep gateway and function logging disabled during this trial.

Both roots pin the same provider packages for Linux and Windows on x86-64.
Use `terraform init -backend=false -lockfile=readonly` and `terraform validate`
in each root for configuration checks without accessing cloud state. When changing the provider, regenerate
both locks with `terraform providers lock -platform=linux_amd64 -platform=windows_amd64`
and compare the version, signing key and archive hashes before committing.

## Restricted gateway

The [gateway-wide security profile](https://yandex.cloud/en/docs/api-gateway/concepts/extensions/sws)
denies requests by default. It allows one source IPv4 address supplied
privately as `stage_ipv4`. Terraform treats this input as sensitive. State
and saved plans still contain the value. Treat them as private. A network
address can be shared and does not authenticate a user or grant access to
course material.

Every preview operation also uses a private
[function authorizer](https://yandex.cloud/ru/docs/api-gateway/concepts/extensions/function-authorizer).
It checks a single `X-Academy-Preview` header for each request, including
static assets and browser returns. The pass is 32 independent random bytes
encoded as lowercase hexadecimal. Its SHA-256 digest and UTC start and end
are the authorizer's only configuration. The end is exclusive and at most
45 minutes after the start. The gateway omits the decision cache TTL.
Any order window must fit entirely inside this interval.

For a closed configuration, `seal_preview` requires a bound gateway, an
expired window and disabled checkout. This permits shutdown after expiry
without issuing another pass. A sealed configuration may refer to a stopped
gateway. It is not a spending limit. Confirm the active function versions,
missing payment bindings and absence of temporary table grants separately.
The preview API still needs its ordinary database and material permissions.
The authorizer package contains only the standalone handler. It has no
application data, execution identity, secret bindings or storage mounts.
The API discards the preview header before calling application logic.
Keep the pass out of browser code, storage, URLs, logs and Terraform.
Preview access grants neither a learner session nor permission to order.

Preview omits order creation, browser returns and the notification route.
Test checkout adds one exception to the network restriction, the exact
`POST /api/result` operation. The function verifies the notification
signature and order before granting access. All other paths, including
browser returns, require both the designated source and the preview pass.

[Advanced Rate Limiter](https://yandex.cloud/en/docs/smartwebsecurity/concepts/arl)
evaluates allowed traffic after the security rules. A single unconditional
quota covers static assets, API calls and notifications together. The
configured threshold is 300 requests per 3,600 seconds. Exceeding it can
also delay a legitimate notification. Reconcile the same order if that
happens. The quota cannot guarantee a spending ceiling or an exact count
over an arbitrary rolling hour. Stop if the active profiles or their
enforcement cannot be verified. No dedicated proxy or WAF is provisioned.

[Function scaling](https://yandex.cloud/en/docs/functions/operations/function/scaling-settings-add)
limits each invoked function to one instance and two calls in progress
per availability zone, including queued calls. Each instance processes one
call at a time. Execution times out after three seconds for the authorizer
and 15 seconds for the API. Check these settings
independently of the gateway. Offline tests cannot establish the effective
limits or the network isolation of a hosted stage.

## Short test window

For this isolated stage a Test merchant is necessary but insufficient to
create an order. The order route accepts only Course 0 at the fixed test
price, an invitation matching the stage digest and a UTC start within
the last 15 minutes. A serializable transaction reserves the single slot
in the same commit as the order. Reopening the browser, redeploying a
function or rotating an invitation cannot free the slot. A restored order
also blocks issuance. Never retry an uncertain handoff automatically. Signed notifications
remain independent of the order window and must still match the stored order.

An explicitly approved manual continuation is limited to the single pending
synthetic Test invoice. It requires separate one-time authorization bound to
that invoice and a fresh invitation. The transaction consumes the approval
before returning the same checkout details. It preserves the reservation and
grants no course rights. A lost response consumes the approval too. Neither
the public UI nor backup restoration supplies that authorization.

The 15-minute window only gates order creation. It does not expire
infrastructure, disable a payment page already issued or cap spending.
Before provisioning, prove all of the following in a disposable plan.

1. Record a start and a hard stop no later than 24 hours after provisioning
   begins. Arrange an independent shutdown trigger, an operator fallback
   and a cost check that includes delayed charges. Skip provisioning if
   any resource cannot be retired on time.
2. Check both buckets deny anonymous reads, listing and configuration
   reads. Check every object ACL and the table permissions independently.
   No shared state, project, bucket or identity may appear in the plan.
3. At completion or on failure, disable new orders, reconcile the sole
   invoice and remove the public entry point and temporary grants.
   Even if no payment was confirmed, do not reopen the slot.
4. Review a teardown plan for the disposable resources only. YDB deletion
   protection and the key lifecycle lock require separate, scoped handling.
   The bootstrap folder and versioned state bucket are protected too.
   Retire the workload first, retain state until verification and account
   for all object versions and any pending key deletion. Never weaken the
   committed protections or use an unreviewed blanket destroy.
5. Verify the gateway is unreachable, temporary access is gone and the
   inventory has no unexpected survivors. Reconcile residual billing after
   delayed deletions. The repository does not schedule cloud operations.

## Delayed payment checks

Only a matching signed notification can move a pending order to `paid`.
Browser returns and receipt addresses confer no rights. A rejected or
interrupted order response leaves the status check and recovery actions
available. The browser never resubmits that order automatically. It checks
the expected test form shape before handing it off. Merchant secrets stay
on the server.

The browser checks a pending order after delays of 4, 8, 16 and 32 seconds.
The per-tab counter survives a language change or reload when session
storage is available. A failed check pauses the timer. A manual check can
resume it after four seconds within the remaining budget. Once the budget
is exhausted, use the manual status button in the same session. It reads
the existing order and can deliver a late confirmation without a second
purchase.

Run `python -m academy.maintenance --db PATH counts` privately to count
`pending`, `paid`, `failed` and `revoked` entries without identifying
learners or orders. Resolve conflicting states against an independent
ledger before restoring. A verified refund requires explicit revocation.
Duplicate confirmations leave granted and revoked orders unchanged.
Failed ledger entries never become paid via notifications. The local
simulator can start a fresh exercise after a simulated failure.

For the isolated one-order test, `python -m academy.maintenance --db PATH check-test-order PHASE`
checks the reservation, exact demo order and recovery index in a single
read-only transaction. Use `empty` before the exercise. After an order, expect
`pending`, `confirmed` (paid, key not yet issued), `recoverable` (paid, current
key indexed), `failed` or `revoked`. Add `--match-invoice` to compare with
one independently obtained invoice on standard input. The output contains
only the matching phase and whether an invoice was compared. The check
returns a nonzero exit status on disagreement. Investigate that same order.
An empty result never authorizes a new attempt. Database evidence alone
cannot establish provider acknowledgment or successful access from a browser.

## Restore drill

Managed YDB Serverless has [automatic backups](https://yandex.cloud/en/docs/ydb/pricing/serverless).
Verify two daily snapshots in the actual stage. Also schedule a daily portable
export at 02:15 UTC on an existing independent backup runner. No schedule is
activated in this PR. Use `bash infra/export.sh --ydb` in the checkout with
`ACADEMY_YDB`, read-only workload credentials, `ACADEMY_RECIPIENT` (age public
recipient), and `ACADEMY_DESTINATION` (rclone remote in another account).
Install `infra/requirements.txt` on the runner. Store the private age identity
elsewhere. Enable object retention outside the primary account, keep 30 daily
and 12 monthly copies, alert on failure and test monthly. The small YDB
export refuses truncated results or more than 500 orders. Replace it with
a paginated, point-in-time export before scaling.

1. Restore to a new isolated database, with traffic and checkout disabled.
   Use a clean test schema for portable restore. Treat exports and the
   reconciliation ledger as sensitive even though they contain only digests.
2. Decrypt the snapshot on a restricted volume. Obtain an independent,
   current ledger indexed by invoice. Reconcile authenticated merchant
   events and the internal order, key rotation and revocation records.
   Each entry needs `course`, `mode`, `amount`, `status` and the current
   `hash` when applicable. Reconcile `email_tag` only for historical records.
   Map refunds to `revoked`. The provider does
   not know the recovery hash. Never infer it from a receipt. Resolve
   missing orders or changed keys using newer protected records. An old
   snapshot alone cannot establish that no refunds occurred.
3. The restore command checks full coverage, blocks discrepancies and
   applies terminal revocations before serving traffic. Sessions are not
   exported. If using a managed database snapshot first, keep it isolated,
   export it and use the same reconciliation step in a clean target.
4. Test recovery of one active and one refunded order, verify counts, then
   switch traffic only after approval. Keep the old database isolated for
   rollback. No automatic provider reconciliation is claimed.

Local commands, using protected temporary paths, with no learner keys
on the command line

```sh
umask 077
python -m academy.maintenance export > .local/orders.json
python -m academy.maintenance revoke INVOICE
python -m academy.maintenance --db .local/clean.db restore .local/orders.json .local/ledger.json
python -m pytest -q tests/test_contract.py -k CleanRestore
```

## Design provenance

Shared header, colors, layout, image fragments and electrical text profiles
follow the company’s public [Articles](https://fuzzy-technologies.com/articles/)
and [Статьи](https://fuzzy-technologies.com/ru/articles/).
Corporate CSS blob `fbe5a7a432ec7f323ec82b1489e7cd91c8fca0e3` and JS blob
`41c96d5e501a3fa276382a9dca6516c490da9a44` provided the source.
The two corporate marks and the 960px team WebP are reused unchanged.
Fira Code is served locally with its OFL license. The light theme adapts the
same tokens. Course pages disable timed effects entirely. Expanded figures
get one opening pulse. Reduced motion disables both. Native MathML preserves
centered mathematical notation without an external script in paid lessons.
