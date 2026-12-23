- **`check-errata-label`** (#2527):
  add a diff-scoped composite action and reusable workflow for a site with a Corrections page.
  It fails a PR that edits a published page unless the PR has the `errata` label and an `Errata:` line,
  or says `Errata: none` with a reason.
