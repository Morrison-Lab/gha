# Notes: `claude-code-review.yml`

## Tests

`.github/workflows/scripts/tests/run-prior-context-tests.sh` runs the step that gives the reviewer
its earlier findings, its earlier reviews, and the author's replies.
Each of the three has its own limit, and the newest of each are kept,
since one limit for all let two long reviews cut off every reply (gha#3256).
Keep the case with two long reviews and one reply.

`.github/workflows/scripts/tests/run-pack-review-payload-tests.sh` and
`.github/workflows/scripts/tests/run-review-job-split-tests.py` pin the
gha#580 credential split.
The pack suite asserts `payload.json`'s key set
and that sidecar files are omitted when the corresponding input is empty
(a missing `review.txt` must not look like a present empty review).
The YAML suite reads `claude-code-review.yml` and `run-claude-review-attempt`
and asserts the facts a future edit could reverse silently:
the model job requests EXACTLY the keys
`contents`/`pull-requests`/`issues`/`actions`/`checks` and no others (the set
is over KEYS; separate per-key assertions pin the values against `write`)
--- so any future addition beyond this v3 baseline fails offline instead of
at a consumer's next PR, which is what gha#830 did not (gha#831, gha#832,
gha#833) ---
so it grants no forge-write and no `id-token: write`,
the posting job holds `pull-requests: write` /
`issues: write` / `actions: read` and does not invoke the model,
`github_token` is forwarded so the App-token write exchange is skipped,
the inline-comment MCP tool is not allowlisted,
pack still runs after a failed `resolve-final` (`!cancelled()` plus
success/failure outcomes;
a default `success()` gate would skip it),
the gha#543 failure notice still posts when the packed artifact is
missing (`!cancelled()` plus `download.outcome != 'success'` ORed with
the loaded `resolve_outcome == 'failure'` path, including a successful
review so Require exiting 1 does not skip the notice),
caller grant lists (the example stub, README, permissions page,
reference Permissions and Example) include `actions: read`,
`post-review` stale-checks against event-pinned
`reviewed-head` (`github.event.pull_request.head.sha`),
falling back to gather-context's stash-head on dispatch,
rather than a later API fetch from the model job,
and the model job resolves `REVIEWED_COMMIT` once from those same two
sources in that same order, passes it to every attempt as
`reviewed-commit`, and the prompt interpolates that one input into both
review-data `commit_sha` templates, with nothing in the composite or the
attempt inputs reading `github.sha` / `GITHUB_SHA` (gha#852).

**`run-review-job-split-tests.py` also asserts that every in-repo composite
output the workflow reads is declared, and derives that check from the
workflow itself instead of from a list kept in the suite (gha#804,
gha#806).**
The step map comes from the parsed YAML and the reads from the raw text,
for the reasons below; neither is a list anybody maintains by hand.
A composite's step outputs are invisible to its caller unless `action.yml`
re-declares them, and gha#804's first draft read two `run-review-guard`
outputs the guard never exposed while every offline suite stayed green.
The first fix scoped the assertion to that one composite by a hard-coded
`fail-check*` step-id prefix; gha#806 replaced the prefix with a map built
from every step whose `uses:` names `Morrison-Lab/gha/.github/actions/<x>@...`
or `./.github/actions/<x>`, collects every `steps.<id>.outputs.<name>` read
from the workflow text, and asserts each name against
`<actions-dir>/<x>/action.yml`'s `outputs:` (the `--actions-dir` flag,
default `.github/actions`, replaced the old `--guard` path).
A third-party action has no local `action.yml`, so its reads are out of
scope, not merely unchecked.
Five things constrain any change to the check.
**The reads are collected from raw text, not parsed expressions.**
An output is read from `if:`, `env:`, `with:`, and job `outputs:` alike,
and a parsed walk that missed one placement would reproduce the
silent-inert bug the check exists for.
Whole-line `#` comments are stripped, so a comment naming an output the
workflow deliberately does not read is not a read.
A trailing comment or a `run:` string naming an output the workflow does
not really read still counts as one, which is the cheap direction: one
line to fix, in the open.
**A read whose step id NO step declares is refused, not skipped.**
GitHub resolves such a read to the empty string, so whatever consumes it is
silently inert -- the gha#804 defect arriving by a typo rather than by a
missing `outputs:` block -- and the pre-gha#806 code reached that read's
`continue` before anything could notice.
**A step id that maps to two different composites is refused outright**,
since a raw-text read cannot be attributed to one of them; the same id
recurring for the SAME composite across jobs (`caller-wf` does) is fine.
A raw-text read cannot be attributed to the JOB it sits in either, so step
ids must be unique across the whole workflow: an id used for a composite
in one job and a `run:` step in another sends the second job's read to the
first job's composite.
The resulting failure names the exact pair, and renaming one id clears it.
**The `uses:` pattern allows nested paths and matches case-insensitively**,
because GitHub resolves `<owner>/<repo>/<path>/<to>/<action>` and owner
names in either case, and under-matching either spelling would silently
skip that step's reads; every path segment must begin with an alphanumeric
or `_`, which is what stops `.` and `..` climbing out of the actions
directory.
**It reports how many step/output pairs it examined, and fails on zero**,
because a step map or read scan that matched nothing would otherwise pass
identically to one that checked everything (38 pairs across 12 composites
on `main` at the time gha#806 landed, all declared).
Eight self-test cases pin the check: dropping a guard output fails (the
remote `uses:` form), dropping a `sum-costs` output fails (the local `./`
form, and a composite other than the guard), a read of a composite with no
local `action.yml` fails, a whole-line comment naming an undeclared output
still passes, one id naming two composites is refused, a nested composite
path is mapped, a read naming an undeclared step id is refused, and a
template whose reads map to no composite fails instead of passing
vacuously.
Eleven mutations were confirmed to turn a named assertion red rather than
assumed to.
Ten of them turn a named SELF-TEST case red: an always-passing declared
check; dropping the remote half of the `uses:` alternation; dropping the
local half; narrowing the read scan back to a `fail-check*` prefix;
skipping a missing `action.yml` instead of failing; leaving whole-line
comments unstripped; skipping an ambiguous id instead of refusing it; an
always-passing zero-pairs guard; forbidding a nested path segment; and
skipping an undeclared step id instead of refusing it.
The eleventh drops `quota_reason` from the real guard's `outputs:`, which
only the LIVE run can catch, since no fixture carries the real composite.
That is the one to keep if the sweep is ever trimmed, being the only
mutation aimed at the artifact the check protects rather than at a fixture.
The `unmapped-reads` fixture keeps an `id:` on both of its steps and points
their `uses:` at third-party actions.
Deleting the ids instead would trip the dangling-read check first, and the
case would go red without ever reaching the zero-pairs guard it exists to
pin -- this repo's own misaimed-mutation lesson, met while writing the
fixture rather than while mutating it.
CI runs the workflow-split assertions and the self-test suite, plus a real
`uses: ./` call to `pack-review-payload` with
`upload: false`, as the `review-job-split` job in `_selftest.yml` -- kept
separate from `review-fail-check` so a failure is attributable at a glance.
`claude-code-review.yml`'s own `@v2` consumption of the new composite is
the usual bootstrap gap until the tag slides.

**The review-data JSON's `commit_sha` and the trailing `Reviewed commit:`
line were produced in different places, which is how they came to name
different commits (gha#852).**
The trailing line is stamped by `post-review` from the SHA its stale check
bounded (`reviewed-head`, then stash-head on dispatch; gha#679), while the
JSON field was a `<sha>` placeholder the reviewer filled in itself, and the
reviewer reached for `GITHUB_SHA` -- which on a `pull_request` event is
GitHub's ephemeral merge ref, a commit on no branch that vanishes when the
PR closes.
Measured on Morrison-Lab/ai-config#3414: the line named the head
`277da5f6` and the field named merge commit `3f1b1d6b`.
Nothing was red, because `check-pr-fully-clean.py` accepts either the
structured field or the body's head SHA, so the defect was latent until a
consumer read `commit_sha` alone -- the field's natural reading.
The fix is one resolution: the model job's `REVIEWED_COMMIT` env reads the
same two sources in the same order as `post-review`'s `COMPARE`, every
attempt passes it as the composite's `reviewed-commit` input, and the
prompt interpolates that input into both `commit_sha` templates and names it
as the commit under review, so the reviewer copies a value rather than
finding one.
The suite pins each hop, and the mutations to keep are the two that leave
the value *correct today* while restoring the split: an attempt resolving
`reviewed-commit` from `github.event.pull_request.head.sha` directly instead
of the env (right on `pull_request`, empty on dispatch, and a second
declaration of the source either way), and the JSON templates naming
different sources (the hidden comment and visible fence are required
identical, so one drifting back to `<sha>` is a silent half-fix).
Eight mutations turn a named case red: `REVIEWED_COMMIT` from `github.sha`,
`REVIEWED_COMMIT` without the stash-head fallback, an attempt bypassing the
env, an attempt input carrying `github.sha`, the two templates disagreeing,
the prompt naming the commit from `github.sha`, the prompt reading
`$GITHUB_SHA`, and the input declaration dropped.
The prompt still says never to substitute `GITHUB_SHA`, and the prose
mention is deliberately not what the scan matches: the negative assertion
keys on an expression (`${{ ... github.sha ... }}`) or a shell read
(`$GITHUB_SHA`), which the corpus's own instruction about them cannot
forge -- the same emitting-form anchoring `check-diff-scoped.sh`'s runtime
guard records.

`run-fixture-tests.sh` gained three assertions alongside it, and the last two
are the ones worth reading.
`failure_kind` is asserted for **every** fixture rather than only the failing
ones, because a stale kind left on a clean run is what would let the comment
describe a failure that did not happen; the exit code and `stub_review` are
identical across `hard-error`, `no-output`, and `high-denial`, so nothing else
in that suite can tell those three apart.
`max_denials` is asserted as an **invariant** instead of per fixture -- it is
written immediately after `denials`, unconditionally, so the two must always
co-occur.
Keying on that relationship rather than on a table means a fixture added later
cannot forget to declare it, and it pins the value, so a caller reading an
empty output and silently falling back to a hard-coded `5` is caught here
rather than on a live review.
The first draft asserted `failure_kind` alone, and dropping the `max_denials`
write was confirmed to pass under it -- an unasserted new output is exactly
what regresses in silence.

`assert_denied_tools_presence` is the third, and it pins a contract that had
been asserted only in prose, and asserted wrongly: `run-review-guard`'s docs
claimed `denied_tools` was set on every exit path, which is false for the two
short-circuit exits that return before the denial count exists.
It asserts presence rather than content -- the value is legitimately empty on
a zero-denial run, so `denied_tools` must be present exactly when `denials` is,
and writing it on the short-circuit path turns the suite red.
The distinction it protects reaches the PR comment: an ABSENT value means
"never counted", an EMPTY-but-present one means "counted, and there were none",
and only the second licenses saying the reviewer was not blocked by
permissions.

`.github/workflows/scripts/tests/run-classify-review-delivery-tests.sh`
exercises `classify-review-delivery.sh` (gha#362) offline against a table of
comment bodies.
That script decides whether a dispatched review actually produced a verdict,
because a run CONCLUSION of `success` is not the same as "produced a verdict"
-- `claude-code-review.yml` deliberately succeeds on a graceful quota skip
(gha#520) and surfaces the skip through a comment, so the run-level conclusion
cannot see the commonest runtime failure there is.
**It tests for FAILURE markers rather than for a positive verdict, and that
direction is the design rather than caution.**
Requiring each agent's success marker means a wrong pattern makes every review
by that agent fall through to a second agent, which costs a duplicate paid
review and, on workflows sharing a per-PR `cancel-in-progress` group, can
cancel the review it was checking.
The failure direction degrades to today's accept-on-success behaviour instead.
It is also complete for the two agents that emit markers, which is what makes
the safe direction the correct one: gha#548 made every no-verdict path in
`claude-code-review.yml` post a failure comment, and `report-gemini-failure`
(gha#379) does the equivalent, so "no failure marker" and "produced a verdict"
coincide there.
The case to keep if the suite is ever trimmed is the discriminating negative:
a failure marker on a **different** run must not decide this one.
Without it, scoping the match to comments naming this run could be dropped and
every other case would still pass.
Four mutations were confirmed to turn the suite red rather than assumed to --
dropping the run-URL scoping, collapsing the two `delivered=true` reasons into
one, deleting a marker from the table, and dropping the self-mod marker
specifically.
**That last marker is the one the list most easily omits**, and #571's review
caught it missing: the `self_mod` and dispatch-guard skips report a job conclusion
of `success` with every post-guard step `skipped`, so nothing about them looks like
a failure, and their skip notices carry the run URL without matching failure wording.
The pre-fix classification was `delivered=true reason=no-failure-marker`, which
is the green-check-no-verdict case the capability exists to close.
`gemini-code-review.yml`'s dispatch guard posts a skip notice on fork
PRs so delivery classification matches it as well (gha#573).
CI runs the suite as the `review-delivery` job in `_selftest.yml`, which also
calls `install-gha-scripts` through two real `uses: ./...` steps: one
installing the classifier and running it on a marker body, for the
`github.action_path`-resolution proof the other composite e2e steps give, and
one asserting a path-bearing filename is refused.
`ai-code-review.yml` does not call any of this yet -- a new composite cannot
gain its first `@v2` caller in the PR that introduces it, so the wiring waits
on the tag slide and is tracked in gha#569.
