# Adding a course

Start with the [lesson design and acceptance guide](lesson-design.md).
Plan the final independent task before drafting the introduction.

The authoring unit is a folder under `courses/` for public course sources.
Write course content in Russian first. Adapt every field, example and hint for
US English in the same commit. Keep engineering documentation in English.
Use a stable ID that starts with a lowercase ASCII letter and contains only
lowercase letters, digits and hyphens. Never recycle an ID for a different product.

## IDs and editions

Keep course IDs immutable across languages and title changes. A different
product such as an advanced course gets a fresh ID. Keep the original course
and its promised steps available under their existing IDs. To stop listing
it, use `listed: false`. Never redirect an entitlement to a replacement.

- The optional `modules` array lists unique module IDs. Each step's `module`
  names one of them. All modules must be used. An older manifest defaults to
  `["main"]` and every unassigned step belongs to `main`. Grouping alone does
  not change delivery or unlock an item.
- Step IDs are unique per course. Practice quiz and exam question IDs share
  a second course-wide namespace. Keep the identity of each question when
  adapting wording. Reuse an ID in another course only for a separate record.
- Optional `aliases` arrays on the course and on individual steps accept
  additional bookmark names using the same ID syntax. For example, adding
  `"aliases": ["beacons"]` to Course 0 and `"aliases": ["start"]` to the
  first lesson resolves `#beacons/start` to `#zero/flash`. These names have
  no effect on API routes, orders, recovery, storage keys or progress imports.
  Keep them unique within their route namespace. Shell routes, ambiguous
  legacy storage keys and collisions with announcements fail validation.
- Set `content_version` and `assessment_version` independently to positive
  integers. Both default to 1. Increment the first for editorial releases,
  including renamed titles. Increment the second when changing grading or
  completion requirements. The builder checks grading against the last
  versioned build and keeps the checksums in the private configuration.
  An older build lacks those checksums. Review its original grading rules
  manually on the first migration.

When replacing an existing build, the builder checks the previous
`build/server.json` before publishing. On a clean runner, provide the last
accepted private configuration explicitly. Do not copy it into Git or the
public site.

```sh
python -m academy.build --previous "$PREVIOUS_SERVER_JSON"
```

A missing product, changed access tier, missing alias, incompatible step or
decreasing version blocks the upgrade and leaves the previous build in place.
For legacy paid courses keep the original public lesson first. Moving a private
lesson into that slot fails even if both version numbers increase.
When both the installed build and an explicit baseline exist, both must
pass validation. A complete pre-versioning manifest is supported. Never
strip checksums or identity fields to make a damaged manifest look older.
A first build without a baseline can validate only the supplied manifests.

### Open modules

For a new modular course, declare `"modules": ["start", "practice"]` and
`"open_modules": ["start"]` and set `module` on each step. The first lesson
must belong to an open module. Membership controls the lesson and its chart,
the learner notebook and its rendered pages, and the exam prompts. Place the
module test in the same module. Grading still requires the Academy service.
Exam keys stay private. A paid course or a demo must retain a restricted
module. A free course opens every module and never needs an order.

Reordering steps cannot change the published visibility of an existing
step. Without `open_modules`, the original Course 0 lessons remain open
and its labs and final exam retain the simulated checkout. The standalone
demo exporter accepts only that legacy policy. Use the local service for
modular demos.

Existing local marks, drafts, orders and v1 encrypted progress files work
without conversion. The optional `first_completion` field records the first
completed edition locally and follows voluntary encrypted transfers.
The builder derives `legacy_required` from the original 1/1 completion rule
(all step IDs or the exam ID) and carries those IDs through subsequent
builds. This field is generated and must stay out of author manifests.
A clean build of a later edition without an original baseline leaves the
requirements unknown.

Local marks and old snapshots without `first_completion` are checked
separately against the original requirements before adding new marks or
merging devices. Without evidence of completion the field stays `null`.
An explicit `null` prevents later imports from inferring history from mixed
marks. The current progress display always follows the current policy.
Later completions cannot replace an earlier record. Restarting clears the
local record. Progress and edition metadata never establish paid access or
serve as a verified certificate.

## Choose the delivery policy

Commit only materials intended for public download. Course 0 is a synthetic
fixture, including its answers. Keep any non-public originals, tests and paid
content in a separate private authoring system. Use an isolated build outside
this repository for such inputs. Before the first push enable the local index
check described in [Contributing](../CONTRIBUTING.md). Select both
`access` and `price` in the manifest. The build rejects unknown modes and
contradictory prices. The browser never receives repository credentials.

| access | price | Public build | Private student bucket |
| --- | --- | --- | --- |
| free | 0.00 | All lessons, sanitized labs and exam prompts under the public site | None |
| demo | 10.00 in Course 0 | All practice lessons and a bilingual warning | Test-only labs and exam |
| paid | Positive RUB, two decimal places | Catalog, outline and the first lesson | Later lessons, labs and exam |

Server-backed builds omit exam keys from every student file. The isolated static demo includes synthetic answers for local grading. A public source file remains readable on GitHub. A free course never
creates a checkout session. The pilot has no live payment adapter, including
for the paid tier. Changing a published free item to paid cannot retract
earlier downloads. Use a new product ID for a different product.

## Catalog and announcements

Every new source manifest requires `conditions`. Provide nonempty Russian
and US English text for `goal`, `audience` and `prerequisites`. Set
`document` to `"none"`. The manifest makes no promise of hosted issuance.
Other document policies fail the build. Only the local Course 0 simulator
advertises its demo certificate through a response header on `/catalog.json`.
The server checks the current order, three open answers, numeric results
from both browser labs and the server-graded exam. It accepts no code.
These checks exercise the demo flow and cannot prove authorship.
Imported marks alone never qualify. Earlier learners can repeat missing
checks without losing their marks or drafts. An existing issued certificate
can be reprinted after restoring the same access and progress.
Use the reviewed example in `courses/zero/course.json`. Earlier published
baselines without these fields still work for upgrade checks.

The outline derives the duration, activities, pass mark and access per step
from the actual course. Keep additional promises out of free text. Use
`/?lang=ru#zero/flash` and `/?lang=en#zero/flash` for direct links. Language
switching keeps the step and updates the address and alternate links.

The catalog lists announcements in the order of `web/upcoming.json`, then
available courses. Use a unique ID, a local SVG name from `COVERS`, bilingual
title, topic, introduction, description and outline. The `free` flag describes
a planned offer only. It never grants access. Announcements have their own
`#preview/<id>` routes and cannot create orders or restore access.
Remove the announcement and update related links when adding a real course.

Set `cover` and bilingual `topic` on a course to customize the card. The
optional `listed` flag defaults to true. False hides the card and shortcut,
but direct lesson URLs still work under the original access policy.
Visibility is not a security control.

Add a bilingual `overview` field to show an introductory page at `#<course-id>`.
The card title and cover open this page. The main action resumes unfinished work
after a learner completes a step. Existing `#<course-id>/<step-id>` links still work.
Each step may include a bilingual `summary`. It introduces the step both in
the outline and under the lesson title. These fields and the exam pass mark
are public. Keep solutions and private material out of them. The overview uses
the course order and durations and never counts as a completed step.

For longer quiz choices, supply `quiz.labels` as a map from every string in
`quiz.options` to its `en` and `ru` text. Responses keep the same values in
both languages. Changing the options requires a new assessment version.

## Lesson order

The optional top-level `navigation` field in `course.json` defaults to
`"sequential"`. Completed steps stay available for review. The first
unfinished step is the only new step a learner can start. The outline,
lesson menus, previous and next links, and bookmarks use the same order.
Opening a later step takes the learner to the first unfinished one.

Set `"navigation": "free"` to allow jumping between steps in that course.
This is independent of `access`, `open_modules` and `completion`. For
example, set free navigation explicitly if learners may start with the
final exam. The browser applies the order to its local progress, including
imported marks. Only the service can grant access to paid materials.
Restoring access on a different device does not import progress.

## Lighthouse observations

Use a `samples` array for one to eight integer counts between zero and
twelve. A zero is an observed interval. Omit the field for no chart.
A count plot cannot show exact time. For a timed lesson supply a
`samples` object with `seconds` (10 or 20), `window` (2.5, 5 or 10) and
`records` (one or two single uppercase labels mapped to sorted, distinct
timestamps, up to 12 each). The plot and keyboard-accessible table share
half-open intervals. Use `timeline` in the exam JSON to keep new times
with the prompts. The publisher draws the diagram and separates grading keys.

Course 0 keeps the original routes, grants, marks and
drafts. Its second edition tracks the new exam pass separately, preserves
the first completion record and offers a one-line output update for old
lab drafts. Pass the previous trusted manifest to retain original requirements
on a clean rebuild. Assessment revision 3 expands the quiz choices while
retaining the same exam, correct answers and lab checks. Revision 2 passes
keep their original version in progress transfers. A saved mark never
grants access. First-time certificate issuance requires a current server
pass. Reprinting an issued certificate keeps the original versions.

## Completion

The optional course field `completion` defaults to `all`. Course 0 uses this
rule. Passing the exam with two skipped labs shows the score and links to the
remaining steps. The student can finish them in either order. The alternative
`exam` requires exactly one exam and treats a passing grade as completion
while still reporting actual step counts. Progress is a learner preference. Never use an imported snapshot as proof of identity or certification.

## Try a second product locally

From the checkout run the following in a Python shell.

```python
from pathlib import Path
from shutil import copytree
from academy.build import Read, Write

source = Path("courses/zero")
dest = Path("courses/south")
copytree(source, dest)
manifest = dest / "course.json"
Write(manifest, dict(Read(manifest), id="south",
    title={"en": "South beacon", "ru": "Южный маяк"},
    label={"en": "Course 1", "ru": "Курс № 1"}))
```

Rebuild and restart. Both products now appear. Try the second lab with the first
purchase. It must still be locked. The automated test uses a temporary folder.
Then change the copy to `access="free", price="0.00"` and rebuild.
Open its lab in a clean browser. A free notebook is served at
`/materials/south/beacon-en.ipynb` with no order. Do not commit the duplicate.

## Edit one step

- For another free step, insert a copy of the lesson object in `course.json`.
  Change its ID, quiz ID, localized text, options, correct answer, hint and
  explanation. Omit `samples` for no chart or supply 1–8 counts from 0 to 12.
  Use `formula` for a standalone TeX expression. Put longer text in UTF-8
  files named `<step>-en.md` and `<step>-ru.md` with `"text": "markdown"`.
  See [the fractions lesson](../courses/zero/fractions-en.md). Inline text
  and notebook introductions also support Markdown. Use `$...$` or `\(...\)`
  for inline math and `$$...$$` or `\[...\]` for display math. The browser
  renders KaTeX's supported commands as MathML. Invalid math stays visible
  as escaped source. Raw HTML, remote images and trusted commands are disabled.
  A course can consist entirely of lessons. Practice quiz answers are public.
- A lab uses `<step>.ipynb` and `<step>.json`. Keep two localized Markdown
  cells with IDs `en` and `ru`. Include zero to sixteen read-only Python cells
  with IDs `data` or `data-<slug>` in execution order and one editable cell
  with ID `edit`. All those cells are student-visible. Set `function` in JSON
  to a Python function accepting a list and returning one number. Supply
  a bilingual `hint` and 1–32 public `examples` with numeric `samples` and
  `expected` values. Include a localized `display` caption only to show
  the first example as a count chart. See [a lab specification](../courses/zero/beacon.json).
- An exam uses `<step>.json`. Set a point threshold. Each choice or numeric
  question has a stable ID, localized prompt, one answer and a review step ID.
  Use an earlier step for review. Numeric grading accepts a comma or period,
  compares exact decimals and rejects non-finite numbers. Hints contain no key.
- The pilot template targets one numeric skill. A new task family, chart type,
  or persistent kernel requires an engine extension. A new
  language variant does not need another dataset, solution or grading rule.

## Publication

Run `python -m academy.build`. The standard library path escapes plain text.
With Quarto 1.8.25 available, `python -m academy.build --quarto` uses
`quarto pandoc` on a reconstructed student notebook without executing code.
Review both visible markdown cells and starter code. Do not put secrets in
visible text. The builder cannot infer whether a sentence is confidential.

The public directory contains the shell, open course data, corporate assets,
the OFL font and a chunked Pyodide runtime. The paid directory contains only
student files and exam prompts. `server.json` stays in the function bundle.
Never upload the build root, CI captures or original notebooks to a public bucket.
Run the README checks on the final build and inspect the rendered lessons.

The page reads the sanitized notebook and edits its last cell. One isolated worker is
discarded per run. It has no Academy DOM, cookie API, session keys or network
access. A learner can still copy visible materials or fake local progress.
A dedicated JupyterLite build adds a file browser, local storage and kernel
lifecycle. The pilot does not need those to teach one function.

## Public information pages

Edit both editions under `web/info/` together. The build renders each document
as standalone HTML with its own address, language links and a printable layout.
Only approved link destinations are supported. Each draft describes the current
test boundary. Check the draft status, course description, real price, availability,
duration, support contacts, data flows and retention before a commercial release.
Personal publication details must stay outside the source tree, tests and CI.

The browser checks an explicit language choice first, then a saved preference.
An optional country hint in the first-party navigation response takes priority
over device language and time zone. The static fallback is approximate.
The application does not send an IP lookup to a third party. The storage
notice controls only its own visibility. Every course uses the same local
file format for progress and drafts. No course can request email recovery
or server storage. Keep the legacy `/consent-*.html` URLs and the
`#email-consent` fragment pointing to the key and progress instructions
so that old bookmarks still work without JavaScript.
