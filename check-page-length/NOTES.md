# Notes: `check-page-length`

## Design

- `check-page-length/` (Python, stdlib only) takes its git, diff, and path-ignore helpers from `check-common/diffscope.py`, the folders it searches for an include from `check-common/includes.py`, and its code-span pattern from `check-common/mdmask.py` (gha#1856), so keep `check-common` beside it.
- Quarto 1.11.10 reads every include whose path has no leading `/` from the folder of the page it renders, and the render fails when the file is not there (gha#3429).
  The other folders that `include_folders` yields matter where the page is not known, as in `include_identity`, which reads one changed line.
  There, an include in a file that is not a page counts as added when two files stand at the paths searched, even if the page reads the same file as before.
  A repoint can still be excused wrongly when the page sits outside the folders above the subfile, such as a deck in `slides/` that includes a file of `chapters/`, and the page's folder holds another file of that name.
- Includes that name no file go to the log, never to an annotation, since annotation-gate fails a pull request on a notice.
