# Synthetic reporting views

The offline rehearsal uses separate inputs and outputs for each view.
Run `python -m pytest -q tests/test_reporting.py tests/test_report_demo.py`. No endpoint, credentials,
tracking or learner history is added. The existing offline pilot dashboard
still reports attempts only. It cannot infer individual learners.

| View | Input scope | Count and denominator |
| --- | --- | --- |
| Delivery | One course and one cutoff in two independently supplied snapshots | Every invoice has one current state. Delivered and waiting counts partition the paid invoices. |
| Learning | One course edition, exercise and observation period | Count each submission once. Passing submissions use all attempts as the denominator. Successful learners use all distinct participants as the denominator. |
| Service | Accepted reports in one intake window | Count accepted categories. Do not equate reports with learners. |

Empty cohorts return zero counts. Do not display a rate for a zero denominator.
Never infer learning or attention from tab duration. Conflicting events or
snapshot disagreement block the corresponding figure.

The harness assigns distinct synthetic viewers before reading inputs. The
viewer ordinal represents an already verified identity. Never accept that
ordinal from a browser as authentication. No raw identifiers are returned.
Before operational use, agree on retention and cohort rules, integrate
individual identity and revocation, and verify the external reconciliation
in #20. No raw attempts, learner IDs or new report data are persisted here.

## Local visual review

Run `python -m academy.report_demo learning --lang en` and open the printed
path. Select `delivery`, `learning` or `service` and either `en` or `ru`. Each
file under `.local/report-samples/` contains just one aggregate based on
fixed examples. It follows the system theme and needs no server, scripts,
network access or account. The selector only chooses synthetic examples.
It must never be used to authorize access to real records.
