# Notes: `check-junk-files`

## Design

  `check-junk-files/` (shell) is a third scoping: it scans neither the diff nor
  the history but the **index** (`git ls-files -i -c -X`), for tracked
  operating-system and editor detritus.
  Diff-scoping is wrong here for the
  opposite reason it is right for `check-new-line-breaks`: a `.DS_Store`
  committed long ago is still a live defect rather than pre-existing drift to
  tolerate, and clearing it costs one command.
  It passes no
  `--exclude-standard`, so a file the caller force-added despite its own
  `.gitignore` is not second-guessed, and its `paths-ignore` becomes git
  **pathspec** exclusions rather than gitignore `!` lines -- negation is
  matched per pattern against the full path, so `!vendor/` re-includes
  `vendor/.DS_Store` not at all and would exempt nothing silently (verified
  against git 2.50.1, both directions).
  Its `patterns` default is deliberately
  the set `usethis::git_vaccinate()` writes (read from `r-lib/usethis`'s own
  `git_ignore_lines`, not from the rendered reference page), plus `._*`,
  `Thumbs.db`, and `desktop.ini`, which vaccination does not cover -- so the
  remedy the failure recommends is never narrower than the check's own scope,
  and the gap is stated rather than left silent.

## Tests

`check-junk-files/tests/test-check-junk-files.sh` is a shell suite driving
`check-junk-files.sh` against throwaway git repos built in `$TMPDIR` -- nothing
committed, for the same reason the `test-coverage` fixture is generated: a
committed `.DS_Store` would be swept into this repo's own `junk-files` selftest
job forever after.
Every fixture is force-added (`git add -Af`), because a developer running the
suite on a vaccinated machine has a global gitignore that silently skips the
very files under test.
CI runs it as the `junk-files-tests` job in `_selftest.yml`, alongside a
`junk-files` job that exercises the real composite: once against this repo's
clean tree, once against a `.DS_Store` staged into the index (the scan reads
the index, so no commit is needed) with `continue-on-error` plus an `outcome`
assertion, and once with that file exempted through `paths-ignore` -- the two
input paths a wiring typo would silently turn into "checks nothing" and
"exempts nothing".
The four cases to keep if the suite is ever trimmed are the negative ones,
because each pins a decision that is silent when reversed: a force-added file
listed in the repo's own `.gitignore` is not reported (passing
`--exclude-standard` reports it), `paths-ignore: 'vendor/'` really exempts the
directory (implementing it as gitignore `!` lines exempts nothing), an empty
pattern set is an error rather than a green check that examined nothing, and a
filename merely *containing* `.DS_Store` is not a match.
All five mutations were confirmed to turn the suite red rather than assumed
to, the sixth being the defaults-agreement check that `action.yml` and
`.github/workflows/check-junk-files.yml` declare the same `patterns` string --
the gha#303 precedent, and here a drift would hand a consumer of the reusable
workflow a different pattern set from a consumer of the composite with nothing
red.
