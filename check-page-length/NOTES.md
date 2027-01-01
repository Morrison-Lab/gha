# Notes: `check-page-length`

## Design

- `check-page-length/` (Python, stdlib only) takes its git, diff, and path-ignore helpers from `check-common/diffscope.py`, the folders it searches for an include from `check-common/includes.py`, and its code-span pattern from `check-common/mdmask.py` (gha#1856), so keep `check-common` beside it.
- Quarto 1.11.10 reads every include whose path has no leading `/` from the folder of the page it renders, and the render fails when the file is not there (gha#3429).
  The other folders that `include_folders` yields matter where the page is not known, as in `include_identity`, which reads one changed line.
  There, a subfile's include that may name two files is never excused, so a repointed line can count as added when the page reads the same file as before.
- Includes that name no file go to the log, never to an annotation, since annotation-gate fails a pull request on a notice.
