# Notes: `check-rubric-checklists`

## Design

  `check-rubric-checklists/` (Python, stdlib only) bundles the composite action, script, and pytest suite
  for flagging a grading rubric (a line opening with `Grading`, `Rubric`, `Marking scheme` or `Mark scheme`) whose block holds no `- [ ]` task-list item;
  it takes the same diff model and is warn-only by default (`fail: false`),
  because Ezra's rule (2026-10-26) is that *most* STEM rubrics are checklists, not all;

- `check-rubric-checklists/` (Python, stdlib only) takes its git, diff, file, and path-ignore helpers from `check-common/diffscope.py` (gha#1856), so keep `check-common` beside it.
