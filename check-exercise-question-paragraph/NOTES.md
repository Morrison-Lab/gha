# Notes: `check-exercise-question-paragraph`

## Design

- `check-exercise-question-paragraph/` (Python, stdlib only) takes its git calls and diff parser from `check-common/diffscope.py` (gha#1856), so keep `check-common` beside it.
  It keeps `_flag` as a name for `diffscope.env_flag`, because `check-exercise-ends-with-task` loads it and calls `_flag` and `wanted_lines`.

## Which verbs start a task

`TASK_VERBS` serves this check and `check-exercise-ends-with-task`, and the two pull in opposite directions:
a missing verb makes the second check flag an exercise that does end with its task,
while an extra verb makes this check flag a setup sentence beside another one.
So add a verb only when exercises rarely open their setup with it.

On 2027-01-01 the list grew from the exercises of lds and ten public notes repositories (gha#3426).
Outtakes were left out of the scan.
On that text, `check-exercise-ends-with-task` went from 365 findings to 258, and every finding that went away had an instruction at its end.
`check-exercise-question-paragraph` lost 32 findings and gained 58, and nearly all of the new ones mix scenario with an instruction.

These words stay off the list because exercises open their setup with them, as in "Split the n observations into batches":
assume, consider, continue, drop, let, load, read, replace, set, split, suppose, and take.
"Use" opens both kinds of sentence, so it needs "to" and a task verb after it.
To weigh another verb, run both checks with `whole-tree` on the notes repositories before and after the change, and read each finding that appears or goes.

## Tests

Run `python3 -m pytest check-exercise-question-paragraph check-exercise-ends-with-task` from the repository root after a change to the list.
