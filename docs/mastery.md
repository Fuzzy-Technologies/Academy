# Course 0 mastery experiment

The study compares four descriptions of the same synthetic work. The CLI
reads only built-in fixtures. Its output has no effect on access, completion,
grades, or certificate eligibility. No learner data is read or written.
The experimental grouping does not change the Course 0 manifest.

## Reproduce the comparison

Use CPython 3.13 or 3.14 and the development dependencies. The research
dependency is [FuzzyRoutines 2.1.0](https://pypi.org/project/fuzzyroutines/2.1.0/).
It is absent from the hosted function and learner runtime.

```sh
python -m pip install -r requirements-dev.txt
python -X utf8 -m academy.mastery --scenario uneven
python -X utf8 -m academy.mastery --scenario retry --lang ru
python -X utf8 -m academy.mastery --scenario tie --lang en --json
python -m pytest -q tests/test_mastery.py
```

The short report shows both retry policies under each aggregation rule.
Use `--json` for the chronological input arrays, fixture and model revisions,
library version, and every intermediate profile. Keep the same revisions
when replaying a comparison. Increment the fixture revision for new evidence
or grouping and the model revision for changes to rules or scale.

## Model 1 and fixture 1

Each observation is an integer from 0 through 100. The eleven required
slots are the three lesson quizzes, two checks per Python lab and the four
final question IDs. They are illustrative measurements. No notebook is
executed. The six lesson-level profiles form three experimental groups.

| Group | Steps |
| --- | --- |
| basics | flash, silence |
| signals | fractions, beacon, drift |
| final | watch |

The first two groups follow the synthetic teaching modules used for
question selection in #25. The final is a separate branch here so the
study can inspect its contribution without assigning exam answers back
to teaching modules. This gives it one third of the hierarchical mean.
The branch has no effect on access, selection or completion rules.

For each exercise take either its best or its latest observation. Compute
each lesson, module and course using the minimum or the arithmetic mean
of its direct children. A mean gives equal weight to siblings at each
level. This gives equal weight to modules of different sizes. For example,
the second drift check contributes 1/18 to the course mean. A missing
exercise suppresses the coordinate and memberships at every ancestor.
Its ID remains visible. Zero is observed evidence. Each comparison also
retains the lowest observed exercise value and every ID tied for it,
even when the overall mean is high.

The model keeps exact fractions until display and classification.
FuzzyRoutines evaluates three triangular terms over the closed interval
[0, 100]. Each triangle has half-width 50 and peaks at 0, 50 or 100.
The report keeps all maximum-membership labels at ties. Membership is
degree of fit to a term. It is neither probability nor a pass threshold.

| Scenario | Minimum | Hierarchical mean | Interpretation |
| --- | --- | --- | --- |
| balanced | 80 | 80 | Equal observations yield the same result under both rules. |
| uneven | 0 | 94.444… | Other observations compensate for a zero in one lab check under the mean. |
| retry | 90 best, 30 latest | 90 best, 80 latest | A later, weaker attempt changes only the latest policy. |
| missing | unavailable | unavailable | The second drift check has no observation. |
| tie | 75 | 75 | Developing and confident each have membership 0.5. |

The grid test varies two attempts over five coordinates for every exercise
against three background levels and four policy pairs. It checks all 21
nodes in each of 3,300 profiles. Raising an existing observation cannot
lower an aggregate. Adding a lower attempt can reduce a latest result.
Individual memberships need not increase as observations improve. The
middle term decreases above its peak. A separate analytical test checks
the three memberships at every integer coordinate, including both ties.
