# Course 0 help rehearsal

The bilingual step panel gives a local next action. Locked steps lead to
the existing key recovery form when that form is available. The panel
does not create orders or send reports when it opens.

To rehearse the optional counter on a synthetic local build, run
`python -m academy.serve --practice-reports`. Use the simulator only.
The normal server, static build and hosted API have no enabled intake.

After an explicit click the local counter accepts only a Course 0 ID,
published revision, known step and issue category. It receives no free
text, answers, cookies or referrer. Within a ten-minute window it accepts
four distinct combinations shared across the simulator. Duplicates consume
no additional capacity. The next valid report or category read clears an
expired set. Stopping the process drops the set. There is no ticket queue.

The in-process `Categories()` iterator supplies only category names to a
local aggregate reader. It takes a snapshot at first consumption, allowing
the reader to check permissions before touching the data. A count measures
distinct accepted combinations in the window, not affected learners.
There is no browser route for reading the counter.

These are synthetic rehearsal limits. Before any hosted intake, review
the minimum data policy, retention and operational limits separately.
