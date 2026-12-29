- `lint-changed-files`, `lint-changed-lines`: when a package that `lintr` or `gh` imports fails to download, the install step now tries it again, and fails if it is still missing.
  Before, `lintr` was installed without it, the step passed, and the lint failed later (gha#3217).
