# Notes: `check-bare-mid`

## Design

- `check-bare-mid/` (Python, stdlib only, from Ezra's question of 2026-12-02 on Morrison-Lab/pds#555 and the sweep in Morrison-Lab/pds#556) flags a bare `\mid` in math on a line a PR adds, and suggests `\condE`, `\condVar`, `\condCov`, `\condPr`, `\condpmf`, `\condpdf`, `\condcdf`, `\given`, `\setbuild`, or `\divides` from Morrison-Lab/macros.
  A longer command (`\midpoint`), a macro definition line, code, comments, and front matter pass.
  It takes the same diff model as `check-number-sets` and blocks by default (`fail: true`).
  A macro-only edit that rewrites an old line counts as an added line, so the other diff-scoped checks judge it again: sweep in batches under the file cap.
  The allow comment needs a reason: `<!-- check-bare-mid: allow: <reason> -->`.
  It takes its math spans from `check-common/mdmask.py`, so keep `check-common` beside it.
  Its env vars use the `CBM_` prefix.
