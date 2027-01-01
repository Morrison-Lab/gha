- `check-exercise-ends-with-task` and `check-exercise-question-paragraph` read past a part label, such as `**(d)**`,
  so "**(d)** Compute ..." counts as an instruction.
  The second check no longer flags a paragraph of instructions that holds a step
  that opens with a verb such as Look, Keep, or Start (#3427).
