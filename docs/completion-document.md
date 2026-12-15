# A private Course 0 completion sample

This offline experiment issues a sample in the language of the completed
course under the synthetic [completion policy](completion.md). It exercises a technical
record of completion. It makes no claim about identity, accreditation,
qualification, independent assessment or authorship. The hosted pilot
does not issue documents.

For a future paid history course, include the Academy PDF in the course
price after the published requirements are met. Free courses default to
no document. A separate paid offer would require a disclosed price and
an explicit choice before any issuance or billing. This fixture accepts
only the demo edition of Course 0. It has no checkout or billing code.

## Local demonstration

Use Python 3.13+, the development requirements and Playwright Chromium.
Run in a fresh checkout. Use only the built-in synthetic learner.

```sh
python -m academy.document_demo issue --lang en
python -m academy.document_demo download
python -m academy.document_demo serve
```

Use `issue --lang ru` for the Russian course. The CLI simulates a course
run in the selected language (English by default). The completion service
records the active course language with its decision. The PDF and active
verification page follow that decision, regardless of browser settings.
To overlay a fixed fictional holder label, append `--with-holder` to
`issue` or `replace`. The sample is anonymous by default. The CLI accepts
no names. Downloads cannot change the holder or language.

Open `.local/completion-demo/sample.pdf` on this computer. The link opens
a script-free verification page on IPv4 loopback,
port 8765. The page shows the original title, UTC issue date, content,
assessment and rule versions and the SHA-256 of the issued file. On
Windows, compare it with the result below. A matching digest confirms
the exact bytes while the record is active.

```powershell
Get-FileHash -Algorithm SHA256 -LiteralPath .local/completion-demo/sample.pdf
```

The status link can be passed to another browser on the same machine
while the verifier runs. It cannot download the PDF. Anyone holding
that link can see the minimal status. Treat both the PDF and link as
private. Use Ctrl+C to stop the server. With `serve --open-download`
the local browser also opens a separate private attachment link valid
only for the lifetime of that server. Browser history may retain links.

Try these operations one at a time in a second terminal.

| Command after `python -m academy.document_demo` | Expected result |
| --- | --- |
| `issue` again | Refuses a second issue |
| `download` | Returns identical bytes, refuses to overwrite a file |
| `replace` | Checks eligibility again, replaces the record and invalidates the first link atomically |
| `revoke` | Stops verification and further downloads, including any replacement |

Replacement repeats the course in the recorded language by default.
Earlier bilingual records retain their verification link and digest until
explicitly replaced or revoked. For a legacy record use `replace --lang ru` or
`replace --lang en` to simulate a new course run.

Move the previous local PDF before another file download. A downloaded
copy cannot be recalled. The verifier treats unknown, replaced and revoked
references identically. Revocation is terminal in this fixture. Use a
fresh checkout for an independent demonstration.

## Shared template and private records

One versioned HTML layout and the Academy artwork serve every sample.
The trusted local command requests issuance after the service replays
the original decision. SQLite keeps a synthetic subject and decision
reference, opaque status token, template version, original title and
language, revisions, issue times, verification origin, optional fictional
holder label, checksums and state. There is no PDF column or per-learner
file cache. The print layout escapes the holder text and never prints
the internal subject. The public status omits both fields.

Issuance prints once in memory to establish the SHA-256 and discards
the bytes. Verification reads the record without starting Chromium.
Each authorized download prints again using the saved inputs, restores
the original UTC PDF timestamps and compares the digest. The service
checks that the record is still active before returning the bytes.
Only an explicit download saves a copy on the learner's device.

Use the same Chromium build, fonts, template revision and artwork for
repeat downloads. Different renderer output fails the digest check.
Keep earlier layouts available across design changes. If an environment
cannot reproduce a file, restore that renderer or explicitly replace
the record. A changed file never silently receives a new digest.

The first open of an older local demo database validates the stored
digests, captures original print times and the verification origin,
and drops the PDF column in a transaction. SQLite then reclaims space.
Earlier downloads on the learner's device remain untouched.

## Data and trust boundaries

The operator must trust the local database. Checksums detect accidental
changes and provide no issuer signature. No real holder data is used.

The HTTP server exposes no listing, write action, learner lookup, progress
or grades. It makes no external calls and includes no analytics. It
disables caching, access logs, referrers and indexing. Only the local CLI
can request issuance, replacement and revocation. None of these files
belongs in a learner package, CI artifact or repository.

The restore test loads a synthetic SQLite image into a separate in-memory
connection, checks integrity and verifies active and retired references.
A separately trusted checkpoint for the **current** image is required.
An old image fails against a later checkpoint. Taking a digest from an
arbitrary restored image cannot establish freshness. This exercise has
no backup service, external log or production recovery guarantee.

```sh
python -m pytest -q tests/test_documents.py tests/test_verification.py tests/test_completion_view.py
```

Before considering real issuance, separately review the actual product
terms and privacy policy, access, retention, withdrawal, reliable history,
and operation of a long-lived verification service. Do not publish this
loopback demonstration or use it for real learners.
