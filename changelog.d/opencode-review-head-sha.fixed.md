- `opencode-code-review.yml` now writes the PR's head commit into the
review-data `commit_sha` and the prompt's first line, rather than leaving a
`<sha>` placeholder for the model to fill (gha#2294).
On `pull_request` it reads the event's head SHA, never `github.sha`, which is
the merge ref (gha#852); on dispatch it asks `gh pr view` for `headRefOid`,
and fails when neither gives a 40-hex SHA.
ai-config's `check-pr-fully-clean.py` matches that field against the PR head
to credit the review as the non-Claude read.
