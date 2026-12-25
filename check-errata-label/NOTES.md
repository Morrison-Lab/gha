# Notes: `check-errata-label`

## Design

- `check-errata-label/` (Python, stdlib only, gha#2527) fails a PR that edits a published page and has neither the `errata` label with an `Errata:` line nor `Errata: none: <reason>`.
  A course site's Corrections page is built from that label and line (Morrison-Lab/csci201#204).
  It accepts a correction only in the form that csci201's `tools/errata.py` reads,
  and `CORRECTION_RE` and `READ_RE` copy that script's `LINE_RE` and `BARE_RE`,
  so a change to one of the two files needs the same change in the other (gha#2860).
  An edit is a change to a page's words or code lines, so a new page, text moved to another file, and relinked or rewrapped prose pass.
  It reads the current description and labels through `check-common/prbody.py`, so its caller grants `pull-requests: read`.
  It has the shape that `content-checks` bundles, but does nothing there, because it fits only a site with a Corrections page.
  Its env vars use the `ERRL_` prefix.

## Tests

`check-errata-label/tests/test_check_errata_label.py` is a pytest suite over
each combination of label and `Errata:` line, what does not count as an edit,
the inputs, and the runs it skips, in throwaway git repositories.
CI runs it in the `errata-label` job in `_selftest-content-checks.yml`, followed by real
`uses: ./check-errata-label` calls over an uncommitted edit.
