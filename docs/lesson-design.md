# Designing a self-paced lesson

## Plan from the last decision

Write the task a learner should be able to do alone. Specify the evidence
you will accept and one plausible mistake that changes the outcome. Work
backwards to the smallest set of earlier actions that teach the task.

Record a brief for each lesson. Include the audience, incoming skill,
observable outcome, dataset and units, required tools, evidence of success,
one boundary case and a route back after an error. Check that the input files
and starting code are available at the point of use.

For example, the museum needs to label an unfamiliar pair of flash charts.
The learner must know when a blank interval counts, compute a mean, read the
times and match a pattern to a description. Asking for a definition of the
mean alone would leave the last two skills untested.

## Build a short sequence

1. Open with a decision. Show why a reasonable first guess could fail.
   Bring forward one useful result from the previous step.
2. Work through one example together. Point to the exact field, mark or
   number behind the conclusion. Use a table for comparable observations
   and a time axis when the spacing itself matters.
3. Give the learner a similar case with one changed condition. Stop before
   the answer. Ask for the action the learner will need later.
4. Respond to the specific attempt. Name the overlooked fact and suggest
   a check. Offer more help on request, starting with where to look, then
   what to compare, then a partial calculation. Allow another attempt.
5. Remove the scaffold. Change the data or order in the final task while
   keeping the skills familiar. Resolve the opening decision and give a
   second setting in which the learner could use the method.

In Course 0, compare a sensor outage with an observed zero, then use an
observed zero in the denominator. Model A and let the learner calculate B.
Ask why a division bug survives a test on [2, 0]. The last charts start at
a different time. A bus timetable offers a final check on what an arrival
count leaves out.

Use natural, direct language for adults. Invite the reader to work with you
on the first example, then hand over the decision. Explain the effect of a
code change, the line of output that tests it and a limit of the example.
Comments earn their place by explaining units, assumptions or a side effect.
Keep optional background out of the main path. Adapt both languages and
preserve the same evidence, IDs and level of help.

## Choose the exercise for its evidence

| What the learner must do | Suitable exercise | What to check |
|---|---|---|
| Choose one defensible interpretation | Single choice | Give each distractor a different reasoning error |
| Compute a quantity | Numeric answer | Specify units, precision and accepted decimal separators |
| Diagnose a program | Runnable example | Check more than one input length and include a boundary case |
| Identify independent conditions | Multiple selection | Explain each selected or omitted condition |
| Connect a cause to an effect | Matching | Check ambiguous pairs with a second reader |
| Justify a recommendation | Written self-check | Give a response format and reveal a worked example after the attempt |

These are design options. Check [the current engine contract](authoring.md)
before promising a widget or automatic grading. An optional self-check can
support reflection without counting toward completion. A learner asked to
produce a working artifact needs a way to try and inspect that artifact.

### Practice answers in the current engine

For a single-choice practice quiz, keep the bilingual `why` for success and
`hint` for further help. An optional `feedback` object maps **each wrong
option** to its own nonempty `en` and `ru` strings. It must omit the correct
option. The learner sees the selected explanation after submitting and can
expand the hint. Older quizzes without this field use the shared hint.
See the `gap` example in [Course 0](../courses/zero/course.json).

Browser practice data can be inspected. Reserve it for low-stakes exercises.
Keep graded exam answers and review mappings on the server. Keep editorial
questions, scoring rubrics, author solutions and private examples out of
learner files. For each graded task record the minimum correct answer,
acceptable alternatives, partial evidence and a critical error separately.

## Establish where the story came from

Keep a private case note with the source, date, permission, allowed details
and publication limits. Ask what initially seemed sensible, what observation
changed the decision, which alternative was dropped, what the change cost,
and where the same advice could cause harm. Collect contrasting examples
such as a mistaken assumption, a trade-off and a rare exception.

- Use first person only after the participant confirms both involvement and
  wording. Never supply invented quotes, deadlines, feelings or figures.
- For a team example, agree on the anonymized roles and sequence of events.
- For a public case, cite the dated primary source and distinguish the
  author's interpretation from the reported observations.
- Label a fictional exercise clearly. Keep the question for a future expert
  interview in private editorial notes.

## Before release

- Map every promised skill to an observable action on an independent input.
- Test a correct solution, a plausible mistake, a boundary case and a retry.
  Verify that feedback and worked answers appear at the intended point.
- Check the learner build for missing data, inaccessible figures, broken
  links, stale translations, hidden answers and editorial notes.
- Try both languages and themes, keyboard navigation, narrow screens and
  zoom. Check resume, drafts, prior credit and access on upgrade.
- Ask an independent target reader to complete the task without coaching.
  Record reading, setup, execution, debugging and retry times separately.
  Note the exact point of hesitation. Automated tests measure software,
  so keep their durations separate from learner and presenter timings.
- Resolve technical and teaching review comments. Confirm source permissions
  and record remaining limits before publication.
