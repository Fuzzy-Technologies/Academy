# Academy test stage

**Unapplied.** No production mode, DNS, Pages, shared Cloud resources or real
transactions. The KZ documentation limits [API Gateway](https://yandex.cloud/ru-kz/docs/api-gateway/pricing)
and [Cloud Functions](https://yandex.cloud/ru-kz/docs/functions/pricing)
to the Russia region. Do not select another region without a placement and
billing decision. The Terraform example targets a separately approved RU stage.

## Trust boundaries

- The HTTPS gateway serves an exact static file list through a read-only
  identity. Its second permission is invoking one private function. The API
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
  links with expiry. Rights are derived from the order's current state.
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
3. After separate approval, bootstrap a new `academy-test` folder, private
   versioned state bucket and empty Lockbox container. Keep the bootstrap
   state encrypted offline. Use a separate state identity with access to
   the state bucket only. Supply short-lived credentials through the
   environment, never HCL, tfvars, plans or code. Use the backend example
   with the actual bucket name. Serialize writers. Keep version recovery
   restricted to administrators.
4. Leave checkout disabled during validation.
   Set `origin` to the exact HTTPS gateway origin after its first provisioning.
   The deliberately unconfigured default rejects browser POSTs. Validate
   table grants, mount, 1.0 envelope, content types, cold starts, storage
   privacy, managed snapshots and short logging. Test recovery and
   revocation in a clean browser. No custom domain
   is needed for these checks.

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
   `hash` when applicable. Map refunds to `revoked`. The provider does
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
