- **`check-bare-mid`**:
  add a diff-scoped composite action and reusable workflow
  that fails a pull request that adds a bare `\mid` in math,
  and suggests `\condE`, `\condVar`, `\condCov`, `\condPr`, `\condpmf`,
  `\condpdf`, `\condcdf`, `\given`, `\setbuild`,
  or `\divides` from the macros library.
  Only lines a PR adds count, so existing pages never block.
