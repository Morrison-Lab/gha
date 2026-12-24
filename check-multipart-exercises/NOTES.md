# Notes: `check-multipart-exercises`

## Design

  `check-multipart-exercises/` (Python, stdlib only, gha#1156) bundles the composite action, script, and pytest suite
  for failing a PR that adds or revises an `exr-` div holding more than one part (list items in one marker style, or inline "(a) first, (b) second");
  it takes the same diff model, but a touched exercise is judged whole and it blocks by default (`fail: true`);

- `check-multipart-exercises/` (Python, stdlib only) takes its git, diff, file, and path-ignore helpers from `check-common/diffscope.py` (gha#1856), so keep `check-common` beside it.
