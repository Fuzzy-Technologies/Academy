# Portable pilot backup

The orders-only export in [operations](operations.md) remains available.
Use this separate operation to include a reviewed release and selected encrypted
progress. Keep all inputs and outputs on restricted volumes outside the checkout.
The build runner needs the age X25519 **public recipient** only. The independent
verifier needs the matching identity. Never put that identity in the inventory,
environment, source, runner or destination.

## Pin the release once

Use a clean checkout of the exact reviewed commit and its intact build.
Install the backup dependencies on both hosts. Use the build dependencies
when preparing the release. The YDB adapter additionally needs the existing
dependencies in the infrastructure directory.

```sh
python -m pip install -r requirements-backup.txt
python -m academy.build
python -m academy.package
python -m academy.backup inventory "$(git rev-parse HEAD)" "$INVENTORY"
```

Record the inventory at release preparation, before transferring any objects.
Keep this trusted file with the release record. Never regenerate it to accept
a failed check. The inventory uses SHA-256 content versions for the tracked
Git tree, Terraform, API and preview function bundles, private configuration, public output,
gateway manifest and all restricted objects. The manifest, separate authorizer
and stage configuration are mandatory. Older inputs without these components
are rejected. Keep their original verifier for historical offline inspection. The
offline check reconstructs the exact routes from the expected learner materials,
checkout policy and course IDs. It checks startup dependencies and rejects an
unmatched test attempt before encryption. The source checkout
must contain the pinned commit. Use a protected local materialization of that
release, including the same function zip. A rebuild may have different bytes.

## Create one encrypted copy

Use a new path on an independent, mounted filesystem supporting hard links.
The recipient is supplied through `ACADEMY_RECIPIENT`. Use a read-only pilot
database or the existing read-only YDB adapter. No scheduling or cloud
provisioning is performed.

```sh
python -m academy.backup create "$INVENTORY" "$OUTPUT" --db "$DATABASE"
```

For YDB, replace `--db "$DATABASE"` with `--ydb` and use the standard pilot
connection environment. Current courses have local-only progress and need no
selection. The optional `--selection "$SELECTION"` is for pre-existing
encrypted packets from older versions only. This private JSON object maps an invoice ID
to its expected positive integer revision. By default none are copied.
The same transaction reads orders and selected snapshots. Missing or changed
revisions, unpaid orders in the selection and truncated reads stop the export.
Sessions, challenges, analytics and plaintext recovery keys are excluded.
Unexpected order fields, unpaired email consent, duplicate recovery indexes
and unknown function files stop verification. The checker rejects common
credential and state paths. Review the pinned source and the release inventory
separately because filenames alone cannot establish that content is safe.

The operation checks all pinned versions and encrypts an in-memory archive.
The pilot limit is 500 orders and a 64 MiB archive. Stage only ciphertext,
read it back and publish without overwriting an existing file. Preserve the
printed SHA-256 and source commit through an independent trusted channel.
Anyone with the public recipient can create a different encrypted file.

## Verify at the independent destination

```sh
python -m academy.backup verify "$OUTPUT" "$REVISION" "$SHA256" --identity "$IDENTITY"
```

Use one age X25519 identity in a private file. Verification checks the expected
ciphertext digest, decrypts in memory, and checks every member, schema,
revision, order count, packet selection and recovery guide without extraction.
Count a copy as complete only on verification success. An interrupted or
unverified transfer is never a successful backup. No completion flag is written
by the producer. Keep the previous verified copy until the new check passes.

The encrypted archive contains `RECOVERY.md`, `manifest.json`, `schema.json`,
`data.json`, `source/` and `objects/`. A restore requires a separate current
ledger and an [isolated recovery drill](restore.md). Verification never grants access.
Use synthetic records and temporary volumes for local acceptance.
