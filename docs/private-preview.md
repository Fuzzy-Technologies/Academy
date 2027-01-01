# Local author preview

Use a separate local checkout for course authoring. Start in the engine checkout with Python 3.13 or later. A first run can download the same pinned rendering assets as a normal build.

```sh
python -m academy.preview --courses ../author-workspace
```

Open the temporary link printed in the terminal. Keep it private. The server binds to 127.0.0.1 on an available port. Use `--port 8123` if needed. Stop with Ctrl+C, edit the source and restart to rebuild. A run uses a temporary site, its own SQLite database and a fresh browser storage namespace. A reload in the same tab keeps the current page. Restarting creates a new run. No cloud configuration, provider credentials or real orders are used.

Do not put the author checkout in this repository. Do not copy it into a public build, CI, logs or an issue. The optional local command is separate from the existing static exports (`python -m academy.preview` and `--demo`). It has no export or deployment switch.

## Choose a source

The checkout must contain a `courses/` directory. Put manifests in **one** of these layouts.

- `preview/<course-id>/course.json` keeps rehearsal specifications separate from manuscripts and is preferred for an editorial repository. The folder name must match the course ID.
- `courses/<course-id>/course.json` accepts a standalone authored course with the same format.

When the only input is a single `courses/*/plan.json` at stage `inventory`, the command explicitly announces a synthetic counting exercise. It imports no manuscripts. A broken manifest fails the build. Do not treat a sample run as acceptance of an authored course.

## Author a rehearsal

Use the [normal course fields](authoring.md) and stable IDs. Supply both English and Russian throughout. Use sequential navigation and completion of all steps. For a paid rehearsal, list the ordered access groups in `modules`, put only the first ID in `open_modules`, and set a positive simulation price such as `"10.00"`. The catalog contains titles, summaries and access information. Keep these fields suitable for free viewing.

### Group lectures independently of access

By default each module is a period. Existing manifests need no edits. When the two differ, declare an ordered `periods` list and set both `period` and `module` on **every** step. The optional `period_titles` object maps each period ID to an EN/RU pair. For example, a course with `"periods": ["pairs", "sums", "totals"]` and `"modules": ["intro", "practice"]` could use the following outline.

| Steps in order | period | module |
|---|---|---|
| Counting in pairs and its period test | pairs | intro |
| Adding pairs | sums | intro |
| Adding triples and the sums test | sums | practice |
| Running totals, its test and the final exam | totals | practice |

With `"open_modules": ["intro"]` the simulated checkout appears before adding triples. A change of access group creates no test. Each period test inherits the last lecture's period and module. Assign the final the same IDs as the last period test and use `"scope": "final"` to show it separately. Keep both lists contiguous and in order. A successful course purchase covers every remaining module. The reader still requires each preceding step.

Each period contains lectures followed by one period test. Put one final exam after the last period test. The final belongs to the last module. Use a single lesson step per lecture. Organize its pages as follows.

```json
{
  "kind": "lesson",
  "id": "groups",
  "module": "first",
  "minutes": 3,
  "title": {"en": "Counting in pairs", "ru": "Считаем парами"},
  "pages": [
    {"id": "pairs", "title": {"en": "Pairs", "ru": "Пары"}, "text": "draft"},
    {"id": "coins", "title": {"en": "Coins", "ru": "Монеты"},
     "text": {"en": "Count three pairs of coins.", "ru": "Посчитайте монеты в трёх парах."}}
  ]
}
```

Each page has a stable ID within its lecture. Its text can be an EN/RU Markdown pair, `"markdown"` for sibling files `<page-id>-ru.md` and `<page-id>-en.md`, or `"draft"` in the preview layout for an explicit pair of editorial files under `courses/<course-id>/modules/<module-id>/lessons/<page-id>/{ru,en}.md`. Only the selected files are read. Keep grading notes and answers out of prose. Use Markdown math within the text. A single-page lecture can use the existing lesson `text` field. Python labs and legacy diagram fields are outside this preview.

The microtest follows the last page. For the lecture above place a standard assessment in `groups.json` beside the manifest. Each question's `review` names its own lecture. A legacy single-choice `quiz` on a lesson is also supported and converted to this server-side path. Its answer-specific feedback stays off the client.

```json
{
  "threshold": 1,
  "questions": [
    {"id": "pair-count", "kind": "number", "review": "groups", "answer": "6",
     "text": {"en": "How many coins?", "ru": "Сколько монет?"}}
  ]
}
```

For a period test or the final use a normal `kind: "exam"` step with `scope: "period"` or `scope: "final"`, respectively. Its adjacent `<step-id>.json` uses the same assessment schema. Review targets name earlier steps. Give each question a course-wide unique ID. Only the existing single-choice and number types are supported. The server grades every submission. The browser receives prompts, scores, thresholds and review targets, never the grading map.

### Include a reviewed figure

Install the existing image dependency with `python -m pip install -r requirements-build.txt`. Add `"figures": ["coins"]` to the page object. Put a single-frame PNG at `figures/coins.png` next to the manifest and add this entry to the adjacent `figures.json`. Replace the placeholder with the lowercase SHA-256 of that exact PNG. The example uses the course ID `counting`, step `groups` and page `pairs` above.

```json
{
  "coins": {
    "course": "counting", "step": "groups", "page": "pairs",
    "position": "inline",
    "alt": {"en": "Six coins arranged in three pairs", "ru": "Шесть монет разложены по парам"},
    "caption": {"en": "Count the pairs first.", "ru": "Сначала посчитайте пары."},
    "approval": "preview",
    "sha256": "<64 lowercase hexadecimal characters>"
  }
}
```

Use `before` or `after` for the edges of a page. For `inline`, put `[[figure:coins]]` on its own line once in **each** translation, between complete Markdown blocks. Keep markup and external URLs out of this register. Raw HTML and Markdown images stay disabled. The preview renders alt text and captions as plain text.

Each figure ID is bound to exactly one course, lecture and page. Record `approval: "preview"` only after a rights review for this mode. Keep the underlying rights register, reviewer notes and original artwork outside the preview inputs. A missing PNG produces a local warning and a text alternative. A mismatched binding, unapproved figure, wrong hash, invalid format, animation or oversize PNG stops the build. The limits are 16 MiB and 16 million pixels. The server serves a fresh raster without source metadata through a run-specific URL. Every request needs the preview invitation and the same access as the lecture. The image is never a static export.

For complete synthetic examples see [the sample generator](../academy/sample.py) and [the independent-period fixture](../tests/test_periods.py). The preview checks the learning flow. It does not certify publication rights, issue a credential or validate a production payment.
