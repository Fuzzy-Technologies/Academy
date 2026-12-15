# What an Academy completion record proves

Decision for the synthetic pilot, updated 2026-12-16. Issue the Academy
PDF in the language of the completed course and keep a private record of
the decision behind it. The PDF states
that the published requirements for a particular course edition were met.
It makes no claim about identity, accreditation, professional qualification,
academic credit, employment or independent examination.

Only synthetic Course 0 records may be used for development. The planned
paid history course includes the Academy PDF once eligible. Free courses
default to no document. A separately priced document requires its own
disclosed offer and explicit choice. No such offer, checkout, external
enrollment or third-party issuance is enabled by this decision.

## Options and trade-offs

| Option | Who makes the claim and how to check it | Portability, privacy and withdrawal | Cost drivers |
| --- | --- | --- | --- |
| Academy PDF | Academy replays the original assessment decision. Compare the file digest and immutable issue details with the current verification response. | A saved file works offline. Current status needs the issuer. Share an opaque link by choice. Replacement retires the old link and revocation prevents future confirmation. | Rendering, shared templates, compact records, reconciliation and recovery. No external exam required. |
| Signed achievement badge | An issuer defines the achievement and signs a learner-specific assertion. A compatible verifier checks issuer, signature, criteria and status. Endorsement requires a separate claim. | A learner can move structured evidence to a compatible wallet. Recipient identifiers and evidence can correlate activity. Plan key rotation, status publication and wallet compatibility. | Signing keys, integration, status hosting, support and optional vendor or certification fees. |
| Independent exam | Another issuer assesses its own syllabus and supplies its own verification service. Passing a course cannot confer that result. | Follow issuer rules for candidate registration, sharing, expiry, retakes and withdrawal. Academy cannot revoke an external result. | Per-attempt and retake fees, candidate support and any identity checks. |
| Regulated award | Require a separate issuer, program and assessment review before making any claim. A logo or signed file alone establishes no entitlement. | Verification, retention, correction and withdrawal depend on the governing scheme. Do not copy learner details or submit records as a side effect of course completion. | Review, program administration, record keeping and any required reporting. |

[1EdTech Open Badges](https://www.1edtech.org/standards/open-badges) describes
signed achievement claims and transfer. The [W3C data model](https://www.w3.org/TR/vc-data-model-2.0/#verification)
distinguishes checking a claim's authenticity from accepting its meaning.
The [W3C status list](https://www.w3.org/TR/vc-bitstring-status-list/#introduction)
explains correlation risks of a per-record lookup. The private pilot uses
a minimal online lookup, with no learner directory, name, request logs,
analytics or third-party resources. Anyone who receives the link can see
the minimal result. A PDF or a forwarded link cannot prove who holds it.

## Synthetic review cases

| Input | Expected result |
| --- | --- |
| Course 0 has browser progress but a missing required lab | Show the missing work. No issue record. |
| Eligible, no explicit request | No PDF or charge. |
| Requested, eligible, current record and matching file | Verify the original localized title, date and versions. Do not expose a learner identifier. |
| Matching link with an altered file | The digest differs. Reject the file even if the linked record is current. |
| Renamed course | The original record keeps the title and rule edition at issuance. |
| Replaced or revoked link, unknown reference, or unavailable verifier | Never show a positive check. A downloaded copy can still exist. |
| External badge or independent exam requested | No enrollment or fee. Require a separately approved benefit, current total price, data flow and exit procedure first. |

Keep provider eligibility, pricing evidence and jurisdiction-specific review
outside the repository. No vendor selection follows from this comparison.
