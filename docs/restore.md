# Isolated pilot recovery

The recovery command consumes the [portable backup](backup.md) and a separate,
current ledger. It creates a private directory with SQLite records and release
files for offline review. It does not host a site, enable checkout, issue an
order, run any restored program, contact a provider or change a cloud database.
Use the reviewed recovery code from a clean installation.
Use `academy.restore` for a full pilot recovery. The orders-only maintenance
import cannot reconstruct the release files, selected progress and complete
recovery state.

## Manual checkpoints

1. Isolate the target and keep checkout, traffic and background jobs
   disabled. Use a new empty directory on a restricted local volume outside Git.
   Keep the private identity on separate protected storage.
2. Obtain the accepted commit and ciphertext SHA-256 from the independent
   release record. Confirm the selected packet revisions and release inventory.
   Stop if either is unavailable or inconsistent.
3. Freeze writes for the drill or take a consistent independent checkpoint.
   Reconcile provider confirmations, refunds, internal revocations, key changes,
   any historical email bindings and legacy progress packets. These records
   cannot be used by the current recovery API. A provider receipt
   alone cannot establish entitlement. Retain the current operation number
   and the digest of the exact ledger bytes through a separate trusted channel.
   Never derive them from the file presented for recovery.

### Ledger contract

Use UTF-8 JSON with unique keys. All fields are required.

| Field | Source |
| --- | --- |
| schema | Integer 1 |
| archive | Expected SHA-256 of the encrypted portable copy |
| operation | Nonnegative integer sequence of the latest confirmed operation |
| as_of | Unix UTC seconds when the independent ledger was checked, at most 300 seconds old and never in the future |
| orders | Current complete order array in the portable pilot format |
| rotations | Invoice to an object containing the archived recovery digest as `before` and the confirmed current digest as `after` for each changed active key |
| progress | Active selected invoice to the SHA-256 of its canonical JSON packet record, including revision |

Use empty objects for empty maps. A missing original digest is JSON null in
the rotation record. Bind each selected packet to the authenticated invoice
and revision at selection time using `Digest(Encode(packet))` from the backup
module. Omit revoked packets from the ledger. Keep all evidence private.
The checkpoint pins the actual history. The freshness window alone cannot
prove that no later revocation occurred. Recheck the latest operation before
relying on a restored environment.

## Automated drill

Install the same backup dependencies on the isolated recovery host. Supply
file paths and independently confirmed hashes, never a secret on the command line.

```sh
python -m academy.restore "$COPY" "$EMPTY_TARGET" \
  --identity "$IDENTITY" --revision "$REVISION" --sha256 "$ARCHIVE_DIGEST" \
  --ledger "$LEDGER" --ledger-sha256 "$LEDGER_DIGEST" --last-operation "$OPERATION"
```

Verification checks every release member before staging. The in-memory
transaction validates schema, the whole empty table, order coverage, unique
indexes, rotations and packet bindings. The order sets must match. Each status
must match the archived status unless the current ledger records a transition
to `revoked`. Even a later confirmation of a pending payment stops the drill.
Reconcile conflicts independently and obtain a consistent copy and checkpoint
before retrying. Revocation is terminal.

Only confirmed active orders retain recovery indexes and selected encrypted
packets. Temporary sessions, pending challenges and `grant:` counters are
excluded. After recovery, each active purchase starts with a fresh quota for
issuing sessions by key. Key rotation alone does not reset that quota. Account
for this reset before enabling any access. The separate one-order limit stays
consumed for every provider test invoice, including pending, failed and revoked
orders. A duplicate confirmation cannot reinstate a revoked purchase.

The command reads back all staged files, checks SQLite integrity and publishes
one `pilot/` directory inside the empty target. Treat interrupted output as
unverified. Do not retry into a nonempty directory. Keep source, instructor
notebooks, function configuration, private objects and the database isolated.
Never serve the recovery directory.

## Verify the result

- Record elapsed seconds and last operation from the aggregate output. Compare
  the order count with the independent ledger. Check every instructor file,
  course object and optional progress revision against the retained inventory.
  The current pilot has no certificate or issued-document table.
- Run `python -m pytest -q -s tests/test_restore.py` with synthetic fixtures
  to verify active access, expired sessions, rotated keys, revocation,
  rollback and negative cases. These checks use the local API in memory.
- For a separately authorized isolated environment, verify the destination
  schema and empty table, compare every restored record and object independently,
  recheck checkout remains disabled and record that drill separately.
  No hosted acceptance, recovery time objective or cutover follows from a
  local test. Keep the source isolated and retain the prior verified copy.
