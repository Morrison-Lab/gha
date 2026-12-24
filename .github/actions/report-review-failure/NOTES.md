# Notes: `.github/actions/report-review-failure`

## Design

- `.github/actions/report-review-failure/` -- wraps
  `scripts/compose-review-failure-report.sh`, which builds the comment
  `claude-code-review.yml` posts when a review run finishes without a usable
  verdict (gha#543).
  Before it, every posting step in that workflow was gated on
  `steps.resolve-final.outcome == 'success'`, so a no-verdict review skipped
  all four together -- the quota notice, the review comment, the cost comment,
  and the collapse step.
  The run spent real money, reddened `require-review`, and left the PR thread
  silent, which from the thread is indistinguishable from a reviewer that has
  not started yet.
  The same silent-thread class gha#360 fixed for the push path and gha#379 for
  the Gemini path.
  Five things constrain any change to it.
  **The script composes; it does not classify.**
  Its two siblings are handed raw error text and must work out what happened,
  whereas here `check-review-execution.sh` has already decided and
  `Resolve final review outcome` has already picked which attempt's decision
  stands.
  So `failure_kind` is an input, and re-deriving it in the workflow would be a
  second copy of one classification, free to drift out of step with the first.
  The script's only judgment about the kind is to normalize an unrecognized
  value to `unknown`, which is why `kind=` is echoed back rather than dropped:
  the caller reports the kind actually used, so a normalization is visible
  instead of silent.
  **The denied-tool line is four-valued, not two.**
  Names known, a real zero, a known count with unavailable names, and no denial
  data at all are different facts, and each licenses a different statement.
  A short-circuited run exits before the guard ever counts denials, so the
  count arrives empty there -- rendering that as "none" would assert the
  reviewer was not blocked by permissions on a run where nothing about
  permissions is known, and would send a triager to the wrong place.
  When a non-zero count is known but tool names are unavailable (such as a scalar
  count without array or a lost sidecar), reporting "not recorded" would falsely
  claim no denial data was produced; the true statement is that the count is
  known with names unavailable (gha#764).
  This is the same distinction `check-review-execution.sh` draws with its own
  `denials_known` flag.
  **The threshold is passed through, never restated.**
  `STUB_RETRY_MAX_DENIALS` is overridable, so a hard-coded `5` here would be
  right only until someone overrode it -- the two-declarations-of-one-default
  problem gha#303 pinned a test against.
  The guard emits `max_denials`, and an empty value drops the threshold clause
  rather than substituting a number nobody compared against.
  **`denied_tools` reaches the calling script through `env:`, never through
  `${{ }}` in a `run:` body.**
  It is assembled from the commands the reviewer attempted, so it is
  agent-authored free text that routinely carries quotes, `$`, `;`, and
  redirects -- gha#541's whole subject was a reviewer reaching for
  `gh pr diff ... > /tmp/pr.diff`.
  The first draft of `Resolve final review outcome` interpolated it inline
  beside the `outcome` and `stub_review` reads already there, which is safe for
  those two (the runner and the guard constrain them to a fixed vocabulary) and
  is arbitrary command execution for this one: a sample carrying `$(...)` runs
  inside a job holding `CLAUDE_CODE_OAUTH_TOKEN`, and needs no quote-breaking to
  do it, since command substitution happens inside the double-quoted assignment.
  Reproduced directly rather than reasoned about, and closed by an `env:`
  assignment, which the runner substitutes rather than bash parsing it.
  `denials`, `max_denials`, and `failure_kind` ride along under the same rule
  even though none of them needs it, so nobody has to re-derive which member of
  the group was the dangerous one.
  The YAML half cannot be unit-tested, so the composer's suite pins the half
  that can: such a value must render verbatim, neither executed nor mangled.
  **The run URL is load-bearing rather than decoration.**
  `claude-code-review.yml`'s collapse step matches comments by the
  `actions/runs/<id>` link in their body, so without it every failed round
  would leave its own permanent, unfoldable copy on the PR.
  That collapse step is gated on this action's `posted` output rather than on
  the failure itself, mirroring gha#434's own fix: folding the previous run's
  notice after a failed post would leave the PR with no explanation at all,
  which is the outcome this action exists to prevent.

## Tests

`.github/workflows/scripts/tests/run-compose-review-failure-report-tests.sh`
exercises `compose-review-failure-report.sh` (see Design above) offline.
The script emits prose, and asserting prose word-for-word produces a suite that
fails on every wording change while catching nothing, so the table asserts two
things only: the four-part output contract by fixed line offset (the same
reasoning `run-classify-push-failure-tests.sh` gives for its own), and the
claims a reader would act on -- which kind was chosen, and whether the
denied-tool line says names, none, count with unavailable names, or not recorded.
The four-case denied-tools group is the part to keep if the suite is ever trimmed, and
its middle case is the trap: an empty denial count must not render as "none",
since that asserts something about permissions on a run that never measured
them.
Seven mutations were confirmed to turn it red rather than assumed to --
collapsing "not recorded" into "none", dropping the contract's blank line,
restoring the duplicated `5` default, accepting any kind verbatim, giving two
kinds the same headline, printing the 999999 sentinel as a count, and `eval`-ing
the denied-command text instead of rendering it verbatim.
That last one is pinned by a single POSITIVE assertion.
A negative counterpart was written and removed: a needle naming the substituted
result is either the bare username, which may legitimately appear elsewhere in
a report, or a marker string no version of the script can emit -- and the
marker form passes under every mutation, which is the same vacuous shape
[the `run-review-guard` notes](../run-review-guard/NOTES.md) record for `must_not_log`.
CI runs it as the `review-failure-report` job in `_selftest.yml`, kept separate
from `review-fail-check` so a failure is attributable at a glance -- the same
one-capability-per-job split `phi-tests` and `gemini-review-fail-check` use.
That job also calls `report-review-failure` through two real `uses:` steps with
`dry-run: true`, for the `github.action_path`-resolution proof the other
composite e2e steps give plus the one thing the offline table cannot reach,
since it calls the script directly and so cannot see whether `action.yml` wires
its inputs through at all.
The second of those two steps is not a duplicate of the first: it pins
normalization, the only judgment the composite makes for itself.
As with `report-push-failure`, `claude-code-review.yml`'s own consumption of
this composite via `@v2` is not covered here -- it does not resolve until `@v2`
is advanced past this capability's merge.
