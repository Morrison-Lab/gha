# Notes: `lint-changed-files`

## Tests

`lint-changed-files/tests/test-lint-r-scope.R` is an R suite over
`lint-r-scope.R`: scope validation, PR-file filtering (removed files
dropped; walking 101 files only proves the walker does not drop list
elements), a grep of `lint-changed-files.R` for `.limit = Inf` (that
is the pagination pin -- `pr_changed_paths` never calls `gh::gh`),
dotfile exclusions (an unchanged `.lintr.R` is excluded; `.git/` is not
listed), and -- when lintr is installed -- the
`changed-files` exclusion pattern plus the DESCRIPTION vs no-DESCRIPTION
split (`lint_package` vs `lint_dir`), and the `linter-call` input that
overrides it, so a Quarto site with a `DESCRIPTION` can lint its `.qmd` chunks (gha#2534).
Another fixture holds a symlink to itself, where the changed file must still
be linted, and reported once (gha#2955).
Those lintr cases `setwd()` into the fixture and pass GitHub-shaped
repo-relative filenames (`dirty.R`, `pkg/R/bad.R`), because
`rel_to_path()` prefix-matches against `path` and an absolute
`tempfile()` path would make every `changed-files` case return empty
lints before lintr runs.
Run it with `Rscript lint-changed-files/tests/test-lint-r-scope.R`; CI
runs it as the `lint-changed-files-tests` job in `_selftest.yml`,
alongside a `lint-changed-files` job that exercises the real composite
(`uses: ./lint-changed-files`, not `@v2`) against a generated project
fixture with no `DESCRIPTION` -- the setup path `lint-changed-lines`
does not cover.
That composite job uses `scope: project` only: untracked fixtures are
invisible to the PR-files API, so `changed-files` `gh::gh` wiring is
not an end-to-end selftest (the same gap `lint-changed-lines` has).
The two fixtures differ in exactly one thing (`<-` vs `=` under a
`.lintr.R` that enables only `assignment_linter`), so a default-config
change on CRAN cannot turn the clean variant red.
The fixture is generated at runtime
(`lint-changed-files/tests/make-fixture.sh`).

## Measurements

Two times to know before you change this action, read from the sites' runs on 2027-01-01:

- **A whole-project lint follows a symlink to the repository itself.**
  `lintr::lint_dir()` then reads every file about 41 times.
  The sites that hold one (acc, itds, lads, mds, pds, sds, and vcods) have their own `lint-project.yaml`, which deletes the link first.
  In mds, lads, and vcods that took the lint step from between 270 and 547 seconds to between 6 and 13 seconds (gha#3408).
  `scope: project` has no such step, because no site with the symlink uses it.
  Excluding the link is no fix, since `lintr` resolves it to the root and excludes the real files.
- **Installing the site's R packages is most of the time of a `changed-files` run.**
  Over each site's last 10 passing runs, the job took 145 to 222 seconds in mds, lads, and vcods,
  and 36 to 50 seconds in sds, whose own workflow installs only `lintr` and three small packages.
  One more run took 405 seconds, because setting up R was slow.
  No input skips the install, because the page builds on the same pull request take far longer, so nobody waits for this job.
