# Optional public metrics rehearsal

Run `python -m pytest -q tests/test_public_metrics.py`. The test serves a
loopback-only prototype to one synthetic browser and intercepts the receiver
in memory. The public build contains neither the script nor a receiver.
No third-party script or counter is configured.

The pilot can send one of two event names, `catalog_view` or
`announcement_view`, after an explicit choice on a recognized public page.
The transport omits credentials and referrers. It never includes a URL,
course, lesson, answer, order, form value or visitor identifier in the
payload. Unknown routes, course views and payment returns are excluded.
Compare the original navigation fragment to the current public page before
counting. A return replaced with the catalog during routing is still a return.
Withdrawal cancels pending requests and disables future events. Nothing
is persisted on reload. Withdrawal cannot retract received events.

Separate consent, retention, receiver and enablement review is outstanding.
Do not treat this synthetic check as authorization for site tracking.
