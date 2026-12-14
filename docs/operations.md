# Academy test stage

The selected region is Russia (`ru-central1`). These instructions describe
a test deployment. CI validates only. Never deploy from a pull request.
Do not use the journal's resources, DNS, production payments or GitHub Pages.

## Trust boundaries

- The HTTPS gateway serves an exact static file list through a read-only
  identity. Free notebooks are sanitized during the private Git build and served
  from that list. Paid files are sent only to a separate private bucket with
  [default KMS encryption](https://yandex.cloud/ru/docs/storage/operations/buckets/encrypt).
  Only the API reader receives decryption access among runtime identities.
  The deployment principal needs KMS encryption and object upload permissions.
  The gateway’s second permission is invoking one private function. The API
  identity can read only the dedicated paid bucket and test secret. Its YDB
  IAM role is connect/describe only. The table owner must also grant select
  and update on `records` to that identity via table ACLs and verify both.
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
  review topics, and stores no attempt log. The closed lab uses public example
  checks inside an opaque sandbox and an offline worker. No user Python is sent
  to the backend. The lab is for learning, not high-stakes certification.
- Store only invoice, course, amount, mode, state, recovery digest and session
  links with expiry. For opt-in email recovery also store a course- and
  mode-scoped HMAC of the verified address, a digest of a random 96-bit
  challenge and rate counters. Rights are derived from the order's current state.
  HTTPS cookies are host-only, HttpOnly, SameSite=Lax and Secure. The loopback
  development cookie works over local HTTP. Tokens have 32 random bytes.
  Copy the key once. A session can replace it. The old digest no longer
  authorizes recovery. Sessions expire after 30 days. Before a live release
  add expired-record cleanup, rate limits and abuse monitoring.
- Gateway request logs are disabled. Function logs are ERROR only. Use
  a dedicated group and set one-day retention in the stage before traffic
  (read-only retention in the pinned Terraform provider). No URL, body,
  signature, cookie, key, learner input or provider contact values in logs.
  The local server suppresses request lines.

## Infrastructure handoff

1. Build, run the tests and package via README. Inspect `build/public`,
   `build/paid` and `build/function.zip` separately. Browser evidence in
   `build/screens` is never a deployment input. Runtime files are split
   below [the gateway response limit](https://yandex.cloud/en/docs/api-gateway/concepts/limits).
2. Validate `infra/bootstrap` and `infra` with `terraform init -backend=false`
   and `terraform validate`. CI only performs these checks and formatting.
   There are no deployment credentials in the workflow.
3. From an approved checkout in the Russian cloud, bootstrap a new `academy-test` folder, private
   versioned state bucket and empty Lockbox container. Keep the bootstrap
   state encrypted offline. Use a separate state identity with access to
   the state bucket only. Supply short-lived credentials through the
   environment, never HCL, tfvars, plans or code. Use the backend example
   with the actual bucket name. Serialize writers. Keep version recovery
   restricted to administrators.
4. For the first preview, pass the bootstrap folder and secret IDs. Leave
   `secret_version_id` empty to disable checkout and callbacks. No merchant
   credentials are needed to obtain the service domain.
   Set `origin` to the exact HTTPS gateway origin after its first provisioning.
   The deliberately unconfigured default rejects browser POSTs. Validate
   table grants, mount, 1.0 envelope, content types, cold starts, storage
   privacy, managed snapshots and short logging. Test recovery and
   revocation in a clean browser. No custom domain
   is needed for these checks.

### Operator sequence

Use an isolated checkout of reviewed develop or a release. Run the README
checks first. Configure the [provider](https://yandex.cloud/ru/docs/terraform/)
and the S3 state backend separately. Keep the bootstrap state on an encrypted
volume outside Git and reuse it on subsequent runs. Supply
`TF_VAR_academy_cloud_id` and a unique `TF_VAR_state_bucket` starting with
`academy-test-state-`. Configure the matching bucket in a protected copy of
[backend.hcl.example](../infra/backend.hcl.example). Review each interactive
plan before accepting it. No step should target existing shared resources.

```sh
terraform -chdir=infra/bootstrap init -lockfile=readonly
terraform -chdir=infra/bootstrap apply -state="$SECURE_DIR/bootstrap.tfstate"
terraform -chdir=infra/bootstrap output -state="$SECURE_DIR/bootstrap.tfstate" stage_ids
# Set TF_VAR_folder_id and TF_VAR_secret_id from stage_ids.
terraform -chdir=infra init -lockfile=readonly -backend-config="$SECURE_DIR/backend.hcl"
terraform -chdir=infra apply
terraform -chdir=infra output -raw api_identity
export TF_VAR_origin="https://$(terraform -chdir=infra output -raw test_domain)"
terraform -chdir=infra apply
```

Check table permissions as described above. Confirm the storage encryption
configuration and the KMS key ID on uploaded objects. Anonymous access and
gateway reads of the paid bucket must fail. Confirm the API can read those
objects only after a test payment. Bucket defaults apply to new writes.
Re-upload any older plaintext objects before enabling a pre-existing stage.

To enable email, use a separate `MAIL_KEY` with at least 32 random bytes
encoded as hex. Set `TF_VAR_recovery_sender`
to a [verified Postbox sender](https://yandex.cloud/ru/docs/postbox/operations/create-address)
in the same folder and grant the API identity `postbox.sender` on that address.
Run the reviewed main apply again. The function uses a per-invocation IAM
token and never stores a mail password. Keep the HMAC key stable and back it
up separately. Losing it disables recovery by email for existing bindings.

Email is linked only from a paid session after code verification. Matching
preserves the local part and lowercases the domain. A verified email grants
a fresh session for that course only. Codes expire in ten minutes, work once
and never appear in URLs. Limits are one send per minute per order and purpose,
with a shared ceiling of 30 sends per hour for this small pilot. Unknown
addresses receive the same generic response. Monitor delivery failures and
add queueing, anti-abuse rules and expiry cleanup before a public launch.
Unlink clears the binding. Revocation blocks both means of recovery.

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
   `hash` and `email_tag` when applicable. Never restore an obsolete binding. Map refunds to `revoked`. The provider does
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
