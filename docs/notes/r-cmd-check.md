# Notes: `r-cmd-check.yml`

## Tests

`.github/workflows/scripts/tests/run-r-cmd-check-workflow-tests.py`
parses `r-cmd-check.yml` and `examples/r-cmd-check.yml` and asserts the
contracts that a live `R CMD check` in this repo cannot: `cache: false` on
the hard job, that job gated to `pull_request`, `_R_CHECK_FORCE_SUGGESTS_`
hard-coded false there, no `linux-container` on that job, `error-on`
defaulting to `'"note"'` on the full matrix and forwarded to that
job's `check-r-package` step, the hard job omitting `error-on` so
r-lib's `'"warning"'` default applies, both jobs setting
`_R_CHECK_CRAN_INCOMING_` from `cran-incoming-remote` (r-lib forces
it false when unset), the full job's Quarto skip keyed on `verse`
rather than every ubuntu cell, the issue-required inputs present,
and the example stub's concurrency group keyed on `github.ref`
rather than `github.head_ref` alone.
This repo is not an R package, so `_selftest.yml`
does not run the reusable workflow end-to-end.
A `uses:` job cannot materialize an R-package fixture the called
workflow's own checkout would see.
Run it
with
`python3 .github/workflows/scripts/tests/run-r-cmd-check-workflow-tests.py --self-test`;
CI runs it as the `r-cmd-check-tests` job.
Fifteen mutations are confirmed
to turn it red: flipping `cache: false`, dropping the `pull_request` gate,
restoring upstream's `github.head_ref`-only concurrency group,
forwarding `inputs.error-on` on the hard job, dropping `error-on` from
the full matrix Check step, dropping `_R_CHECK_CRAN_INCOMING_`,
dropping `_R_CHECK_FORCE_SUGGESTS_` from the full job, restoring rpt's
skip-Quarto-on-every-ubuntu condition, a verse-only skip that is
not limited to `ubuntu-latest`, dropping `PKG_INCLUDE_LINKINGTO`,
dropping `julia-actions/cache`, dropping Julia project instantiation,
dropping the `install-packages` step, dropping macOS brew install, and breaking the
exact `' gettext '` token match.
