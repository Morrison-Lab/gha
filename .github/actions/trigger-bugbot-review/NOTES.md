# Notes: `.github/actions/trigger-bugbot-review`

## Design

- `.github/actions/trigger-bugbot-review/` -- wraps
  `scripts/trigger-bugbot-review.sh`, which POSTs a PR URL to
  `https://api.cursor.com/bugbot/review` and fails unless the API returns
  `"outcome":"success"` plus a `request_id`.
  `cursor-code-review.yml` calls it so the reusable workflow can queue a
  Cursor Bugbot review without the caller's checkout containing this repo's
  scripts (`github.action_path`, same reason as `build-reviewer-args`).
  Success means queued: Bugbot posts comments and the `Cursor Bugbot` check
  itself, asynchronously.
  The API is Enterprise-scoped (`admin:*`); Team/individual installs enable
  Bugbot in the Cursor dashboard instead.
  A Team-plan key is not "almost Enterprise": the queue step fails with
  `HTTP 401: Invalid Team API Key` (dogfood `cursor-review.yml`, run
  32694255358, 2026-08-24, gha#601).
  That error means the secret reached Cursor and was rejected;
  it is not a missing `secrets:` mapping.
  The key is sent as an `Authorization: Basic` header via curl `--config`,
  not on argv, and the script never prints it.
  `--header` is not enough: it still puts the base64 credential on curl's
  argv (`ps` / `/proc/<pid>/cmdline`).
  jq's `//` treats JSON `false` as empty, so `.dry_run // empty` drops the
  common `"dry_run":false` response and falls back to the locally requested
  value (gha#511); parse with a null check instead.

## Tests

`.github/workflows/scripts/tests/run-trigger-bugbot-review-tests.sh`
exercises `trigger-bugbot-review.sh` (see Design above) offline against a
stub `curl`: a successful queue, `DRY_RUN=true` in the JSON body, HTTP 400
when Bugbot is disabled for the repo, HTTP 401, a curl transport failure,
a 2xx body with `"outcome":"error"`, and missing `CURSOR_API_KEY` /
`PR_URL`.
The stub is the coverage that matters, because `_selftest.yml` cannot call
`api.cursor.com` and a live queue would bill.
Two of its cases are the ones to keep if the suite is ever trimmed
(gha#511):
a `"dry_run":false` API body must win over a local `DRY_RUN=true`,
and the stub's captured argv must not contain `Authorization` or the
raw key -- the `--header` form put the base64 credential on argv even
though the comments claimed otherwise.
CI runs the suite as the `cursor-review-check` job, which also calls
`trigger-bugbot-review` through a real `uses:` step with that same stub on
`CURL_BIN`, proving `github.action_path` resolution.
`cursor-code-review.yml`'s own consumption of the composite via `@v2` is
not covered here -- it does not resolve until `@v2` is advanced past this
capability's merge.
