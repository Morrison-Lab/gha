# Notes: `.github/actions/report-gemini-failure`

## Design

- `.github/actions/report-gemini-failure/` -- wraps
  `scripts/classify-gemini-failure.sh`, which reads a failed
  `google-github-actions/run-gemini-cli` call's `error` output and names the
  failure kind (`quota-or-auth` -- rate-limit, auth rejection, or a suspended
  project, all graceful-skip -- or `other`, a genuine failure) plus advice.
  Deliberately simpler than `classify-push-failure.sh`: there is no patch to
  withhold and no credential to redact, since the input is API error text
  rather than a git push log, and the classifier itself does not embed the
  raw error output -- that stays the composite's job. The composite's
  `fence_for()`/`truncate_to_bytes()` helpers live in
  `scripts/fence-and-truncate.sh`, sourced by both this composite and
  `report-push-failure` -- extracted rather than pasted twice, per this
  file's own "factor shared logic into reusable units rather than copying it
  between files" guidance (gha#380 review finding 3).
  `classify-gemini-failure.sh`'s own quota/auth regex only matches
  distinctive markers (`RESOURCE_EXHAUSTED`, `PERMISSION_DENIED`, a `"code"`
  JSON key or `HTTP` status line paired with 401/403/429, etc.), never a bare
  status code or a generic word like `disabled`/`billing` on its own --
  `run-gemini-cli`'s `error` output is raw stderr when stderr isn't valid
  JSON, so an unanchored alternative matches ordinary text in a realistic
  multi-line stack trace (a Node stack trace's own line:column numbers, an
  unrelated MCP log line) and would misclassify a genuine bug as a graceful
  skip -- exactly the failure mode this script's header comment says must
  never happen (gha#380 review finding 1).
  `gemini.yml` and `gemini-code-review.yml` both call it from a step gated on
  `steps.gemini-run.outcome == 'failure'`: a `quota-or-auth` classification
  posts a `> [!WARNING]` comment and stops there, deliberately never
  retried -- retrying a suspended or rate-limited key wastes CI time and can
  look like continued automated abuse to Google, which is the opposite of
  what should happen. An `other` classification still posts (with a
  `> [!CAUTION]` framing) but the calling workflow fails the check for real,
  the same two-tier structure `report-push-failure`'s `kind` decides.
  `gemini-code-review.yml` additionally gates a `require-review` job
  (mirroring `claude-code-review.yml`'s own) on this: it skips gray rather
  than red when the review was a graceful quota/auth skip, or when a
  dispatch-guard block left the underlying `review` job's own result at
  `success` with no review having actually run (`dispatch_guard_blocked`
  output -- unlike `claude-code-review.yml`'s dispatch-guard, which lives in
  a separate job and gates `claude-review`'s job-level `if:` directly,
  `gemini-code-review.yml`'s dispatch-guard is a step inside the same job as
  the review itself, so blocking it only skips downstream steps rather than
  the job as a whole). Consumers gating merges on this workflow should use
  `review / require-review`, not `review / review`, for the same reason
  `claude-code-review.yml`'s own header documents. Its `review` job shares a
  `cancel-in-progress` concurrency group across the automatic `pull_request`
  trigger and `gemini.yml`'s `@gemini review` dispatch, the same race
  [the review verdict lessons](../../../docs/lessons/review-verdicts.md) document for
  `claude-code-review.yml` (gha#585). (Added after the "Default
  Gemini Project" API-key suspension incident, 2026-07-30, gha#379 -- see the
  Tests section of this file for the offline coverage and the `_selftest.yml`
  end-to-end proof.)

## Tests

`.github/workflows/scripts/tests/run-classify-gemini-failure-tests.sh`
exercises `classify-gemini-failure.sh` (see Design above) offline against a
table of `run-gemini-cli` `error` outputs: a 429/`RESOURCE_EXHAUSTED` quota
blob, a 403/`PERMISSION_DENIED` auth rejection, plain suspended-project and
rate-limit wording with no JSON envelope, and cases that must fall through to
`other` (a malformed-request/`INVALID_ARGUMENT` blob, a network timeout, an
empty error output) -- the last group matters as much as the first, since a
genuine bug swallowed into the graceful-skip path would silently stop failing
the check it should fail. Three more regression fixtures pin the anchoring
fix from gha#380 review finding 1: a stack trace whose line:column number
contains a bare `429` substring, an MCP log line carrying the bare word
`disabled`, and a bare `HTTP 429` status line with no other marker present --
the first two must classify `other` (the pre-fix regex matched either as a
substring), the third must still classify `quota-or-auth` via the anchored
`HTTP`-status-line alternative.
It pins the four-part output contract (`kind=`, `headline=`, blank line,
advice) by fixed line offset, the same reasoning
`run-classify-push-failure-tests.sh` gives, and separately asserts the advice
never embeds the raw error output itself -- that split is deliberate (see
Design above), so a test asserting the *opposite* would be asserting a
regression.
CI runs this suite as a step in the new `gemini-review-fail-check` job, which
also calls `report-gemini-failure` itself through two real `uses:` steps with
`dry-run: true` -- one quota-or-auth fixture, one genuine (`other`) fixture --
proving `github.action_path` resolution end-to-end, the same proof
`run-review-guard`'s/`report-push-failure`'s own e2e steps give.
Kept as its own job rather than folded into `review-fail-check`, so a
failure here is attributable at a glance -- the same one-capability-per-job
split `phi-tests`/`new-line-breaks-tests` already use.
As with `report-push-failure`, `gemini.yml`'s/`gemini-code-review.yml`'s own
consumption of this composite via `@v2` is not covered here -- it does not
resolve until `@v2` is advanced past this capability's merge.
