# Notes: `.github/actions/open-failure-issue`

## Design

- `.github/actions/open-failure-issue/` -- wraps two scripts:
  `scripts/select-existing-issue.sh`, which picks the open issue an automated
  failure report should be appended to (exact, case-sensitive title match;
  lowest number wins when duplicates already exist), and
  `scripts/split-csv-list.sh`, which splits and trims the comma-separated
  `labels` input so each name is passed as its own `--label`. That second one
  is the gha#253 bug class again: `gh issue create --label` is a Cobra
  StringSlice, which splits on commas without trimming, so a natural
  `bug, automated` yields a second item beginning with a space, which matches
  no label and fails the whole call. `build-reviewer-args.sh` delegates its
  own split/trim to the same script, so the repo has one CSV splitter rather
  than two. The composite does the
  `gh` calls around it: list open issues, then either comment on the match or
  file a new issue. `report-failure.yml` and `check-links.yml` both call it.
  Two behaviors
  worth knowing before changing it: a label the calling repository does not
  define is dropped with a warning and the issue is filed anyway, since losing
  a failure report over a missing label is the worse outcome; and `dry-run`
  exists so `_selftest.yml` can exercise the action for real without filing an
  issue on every selftest run (the lookup still runs, so it needs only
  `issues: read`).

## Tests

`.github/workflows/scripts/tests/run-select-existing-issue-tests.sh` exercises
`select-existing-issue.sh` (see Design above) offline against a table of
`(title, open-issues)` pairs, including the no-match, prefix-is-not-a-match,
case-sensitivity, and already-duplicated cases;
`run-split-csv-list-tests.sh` does the same for `split-csv-list.sh`, covering
the space-after-comma case that motivated it and asserting that a label's
internal spaces survive trimming (`good first issue` is a real label). CI runs
both in the `failure-issue` job of `_selftest.yml`. That job also calls
`open-failure-issue` itself through a real `uses:` step with `dry-run: true`
-- the same `github.action_path`-resolution proof the `run-review-guard` /
`build-reviewer-args` e2e steps give, and the reason `dry-run` exists at all:
without it the only end-to-end call would file an issue on this repo every
selftest run. As with `request-dependabot-review`, the `report-failure.yml`
reusable-workflow layer above the composite is not covered -- it calls the
action via `Morrison-Lab/gha/...@v2`, which does not resolve until `@v2` is
advanced past this capability's merge -- so the job tests the composite
directly, the same "local composite, not the full reusable-workflow chain"
precedent `coverage` and `dependabot-review` use.
