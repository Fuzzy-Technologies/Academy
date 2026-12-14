# Adding a course

The authoring unit is a folder under `courses/` for public course sources.
Write course content in Russian first. Adapt every field, example and hint for
US English in the same commit. Keep engineering documentation in English.
Use a stable ID that starts with a lowercase ASCII letter and contains only
lowercase letters, digits and hyphens. Never recycle an ID for a different product.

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
Each step may include a bilingual `summary`. These fields and the exam pass mark
are public. Keep solutions and private material out of them. The overview uses
the course order and durations and never counts as a completed step.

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
The application does not send an IP lookup to a third party. Storage notice
dismissal is independent from optional, versioned recovery email consent.
The `consent` text is a separate section of each privacy policy. Link to
`/privacy-ru.html#email-consent` or `/privacy-en.html#email-consent` from the
optional recovery form. The old consent URLs forward to those sections.
