- **The review workflows' dispatch guards no longer claim to block
  Dependabot PRs** (#2840).
  Each guard compared `gh pr view`'s author login to `dependabot[bot]`,
  but `gh` prints a bot's login as `app/dependabot`
  ([`Author.MarshalJSON` in cli/cli](https://github.com/cli/cli/blob/trunk/api/queries_issue.go)),
  so the test never
  matched and dispatched reviews of Dependabot PRs already ran.
  The Dependabot half is gone from all five guards, and their messages and
  step names now say fork PRs only, since a dispatched review is how a
  Dependabot PR gets the clean review its merge needs.
  `run-review-job-split-tests.py` fails if a review workflow compares that
  login to a `[bot]` name again.
