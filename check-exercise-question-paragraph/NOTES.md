# Notes: `check-exercise-question-paragraph`

## Design

- `check-exercise-question-paragraph/` (Python, stdlib only) takes its git calls and diff parser from `check-common/diffscope.py` (gha#1856), so keep `check-common` beside it.
  It keeps `_flag` as a name for `diffscope.env_flag`, because `check-exercise-ends-with-task` loads it and calls `_flag` and `wanted_lines`.

## Which verbs start a task

`TASK_VERBS` serves this check and `check-exercise-ends-with-task`, and the two pull in opposite directions:
a missing verb makes the second check flag an exercise that does end with its task,
while an extra verb makes this check flag a setup sentence beside another one.
So add a verb only when exercises rarely open their setup with it.

On 2027-01-01 the list grew from the exercises of lds and ten public notes repositories, without their outtakes (gha#3426).
On that text, `check-exercise-ends-with-task` went from 365 findings to 97.
`check-exercise-question-paragraph` lost 47 findings and gained 100.
Most of the new ones mix scenario with an instruction.
At least nine of the others held only instructions, but the check missed one, such as "Keep a state of two numbers."
`STEP_RE`, `PART_LABEL_RE`, and the verb "extract" cleared nine (gha#3427).
With these changes and the verb "maximize", the paragraph check went from 604 findings to 589, and `check-exercise-ends-with-task` from 97 to 94.
A paragraph that opens with a `SETUP_RE` verb, such as "Split the players into two halves", is still reported when a task follows,
because the check reads that sentence as setup.
The list is not complete: add a verb when an exercise shows one that is missing.

Exercises open their setup with some imperatives, as in "Split the n observations into batches".
`SETUP_RE` holds the ones that can also start an instruction, so they need a task verb later in the sentence.
Assume, consider, continue, let, and suppose are in neither list, so they always start scenario.

The rules read words, not grammar, so a noun that looks like a verb can pass for an instruction,
as in "Use the training and test sets."
If that makes this check report a paragraph of setup, `question-paragraph-ok` exempts the exercise.
`check-exercise-ends-with-task` stays silent on an exercise that ends with such a sentence, so reviewers must catch it.
In the same way, "Start dates vary by clinic." reads as a step, so the paragraph check does not count it as scenario.

To weigh another verb, run both checks with `whole-tree` on the notes repositories before and after the change, and read each finding that appears or goes.

## Tests

Run `python3 -m pytest check-exercise-question-paragraph check-exercise-ends-with-task` from the repository root after a change to either list.
