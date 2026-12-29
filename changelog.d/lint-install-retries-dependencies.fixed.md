- `lint-changed-files`, `lint-changed-lines`: when a package that `lintr` or `gh` imports fails to download, the install step now tries it again, and fails if it is still missing.
  Before, `lintr` was installed without it, the step passed, and the lint failed later (gha#3217).
  The step also tries again what the `extra-packages` import.
  If one of those is still missing, the step warns, except in `lint-changed-lines` without renv and with no `DESCRIPTION` or with `install-package: false`, where it fails.
