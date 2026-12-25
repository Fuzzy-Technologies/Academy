# Transferable offer rehearsal

Run `python -m pytest -q tests/test_offer_demo.py` against disposable
synthetic databases only. The module is outside the runtime package. It
has no web endpoint, outbound delivery, payment action or discount value.

A versioned campaign names one source and one different destination. Only
a confirmed purchase and completion for the same synthetic source and
participant qualify. A private issuance marker limits that person to one
offer per campaign, even after revocation or replay. The total limit counts
issuance, including codes later revoked. A changed policy needs a new name.

The code is returned once and never placed in a URL. The private fixture
stores a digest, synthetic ordinal, original terms and transition times.
Any bearer can redeem for the matching destination while the source facts
remain valid. Expiry is exclusive. A single transaction commits issuance
or the terminal transition. No course access or payment record is created.

An explicit cancellation can also use the original campaign and synthetic
issuer ordinal. It cross-checks the issuance marker and the original terms
without requiring the transferable value. Concurrent cancellation and use
commit exactly one terminal decision. Repeated cancellation leaves the first
decision intact. No automatic refund policy is implied.

Both released courses, pricing approval, authoritative eligibility,
delivery and lifecycle review remain separate prerequisites.
