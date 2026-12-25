# Lessons: review verdicts

## A canceled review skips require-review and require-clean-verdict gracefully (gha#585, gha#767)

`claude-code-review.yml`'s model path is concurrency-grouped per PR
(`claude-review-<PR>`, `cancel-in-progress: true`) on `preempt-previous`
and `claude-review`, across BOTH the automatic
`pull_request`-triggered review and claude.yml's comment-triggered (`@claude
review`) re-dispatch. Stash/restore (`gather-context` / `post-review`) use
a separate non-canceling group so a cancelled run's restore cannot cancel
the successor's model job.
`preempt-previous` is an echo in the canceling group; it does not wait
for the predecessor's post-review.
When a push and an `@claude review` comment land close
together -- or claude.yml's agent run finishes and re-dispatches a review a
minute or two later, landing on top of the next push's auto-review -- the two
reviews race and one cancels the other.

The `require-review` and `require-clean-verdict` gate jobs treat a cancelled run
as a graceful skip rather than an outright failure (gha#585, gha#767), allowing
surviving and subsequent reviews to proceed cleanly without leaving a
false-negative red check on superseded runs.
To avoid causing unnecessary cancellations: don't post
`@claude review` immediately after pushing a commit on a PR using this
workflow; let the automatic review run alone, or wait for any in-flight
dispatched review to finish first. (See the `claude-review` job's
`concurrency:` comment in `.github/workflows/claude-code-review.yml` for the
full mechanism.)

**The same race fires from two plain pushes close together, not just a push
plus an `@claude review` comment.** Pushing two commits back-to-back (e.g. a
code fix, then a small follow-up doc/memory commit) triggers two separate
`pull_request`-type review runs; the second cancels the first via the same
concurrency group. Don't chase this either --
and don't bother "fixing" the

workflow to prevent it: `cancel-in-progress` on a stale commit's review is
the *correct*, intended behavior (only the latest commit's review matters,
and canceling a stale run saves CI time), not a defect. A debounce to
coalesce rapid pushes would trade away review latency on every normal
single-push PR just to suppress a cosmetic, self-resolving non-issue on the
rare double-push. The fix is behavioral: batch closely-related changes into
one commit/push instead of two in quick succession.

**gha#342's in-job gate is already at `@v2`; this PR's leftover is a
runner, not a re-dispatch.**
`claude-bot.yml` still gates on `contains(body, '@claude')`, so a comment
writing the mention inside backticks -- exactly what explaining any of this
requires -- still starts a job: the full agent job on current `@v2` pins,
and only `mention-filter` after this PR's tag slides.
The in-job stripper already withholds the billed agent run and the review
re-dispatch, so quoting no longer cancels an in-flight `claude-review` the
way the pre-#342 world did.
Until `@v2` slides past this PR, quoting still spends that agent-job
runner minute (and the issue/PR concurrency slot).
After the slide, only `mention-filter` starts, and the defang mitigation
can be dropped.

**Cheap self-check before investigating a post-push `require-review`/`require-clean-verdict`/`claude-review` failure:**
compare the failing check's commit SHA against the PR's *current* head SHA
(`pull_request_read` method `get`, its `head.sha` field). If they don't
match, the event is almost certainly this exact race on a now-superseded
commit -- skip straight to "wait for the head commit's review" instead of
spending a tool call fetching the workflow run to confirm `cancelled` vs
`failure`. This shortcut is scoped to the two jobs that actually run under
`cancel-in-progress: true` (`claude-review`/`preview`) -- `_selftest.yml`'s
jobs (`check-links`, `phi-tests`, `bib`, `coverage`, `review-fail-check`,
etc.) have no `concurrency:` block, so a `failure` there on a non-head SHA
is a real result the reader hasn't re-checked yet, not this race; don't
apply the shortcut outside `claude-review`/`require-review`/`require-clean-verdict`/`preview`.
(`Lacaedemon/sparta` PR #780, 2026-07-12: two pushes 3 minutes apart
triggered exactly this on `require-review`; confirmed via `actions_get`
`get_workflow_run` that the failing check's conclusion was `cancelled` on
the non-head SHA, matching this pattern.)

## `require-clean-verdict`: Opt-in server-side verdict gate (gha#767)

`claude-code-review.yml` provides two sibling gate jobs:

- `require-review`: Asserts review **delivery** (the review ran and posted).
  It goes green on any completed, posted review (even one with findings) and fails
  red only on review crashes/errors.

- `require-clean-verdict`: Asserts an **affirmatively clean verdict**
  ("Ready for merge", "Clean", "Approved").
  It goes green when the review completed, was posted for the current PR head,
  and produced a clean verdict without unaddressed blocking findings;
  it goes red on "Needs more work", "Changes requested", "Blocked",
  or review errors.

Both gate jobs skip gray when no review was due, or a newer run owns the verdict:

- `claude-review` was skipped (draft PR, fork, bot author, or dispatch guard blocked);
- `claude-review` was cancelled by a newer run (`cancel-in-progress`);
- `post-review` reported the review stale because PR head moved (`stale=true`).

On two more paths `require-review` skips gray and `require-clean-verdict`
fails red (gha#1019):

- Account API quota was exhausted (`quota_exhausted=true`);
- Default-branch workflow restore failed (`self_mod=true`).

Both leave the current head unreviewed with no newer run coming.
GitHub counts a skipped required check as passing, so a gray
`require-clean-verdict` there let an unreviewed PR read as merge-clean
(measured on Morrison-Lab/lds#454, run 37671849851).
`require-review` keeps the gray skip because it attests delivery, and the
skip notice was delivered.

To get a review after a quota skip, re-run **all** jobs of the run
(`POST /repos/{owner}/{repo}/actions/runs/{run_id}/rerun`) or push a new commit.
"Re-run failed jobs" repeats only `require-clean-verdict`,
because the skipped `claude-review` job concluded `success`
(gha#2268, measured on run 46797415969).
It starts no new review, so the gate passes only if a fallback review
or a newer clean review of the head has been recorded since.
A `/review` comment also works,
except on a PR that edits a top-level workflow file, where it is skipped (gha#921).

Consumers requiring server-side merge blocking can add
`review / require-clean-verdict` to branch protection / repository ruleset
required checks.

## Green `require-review` is not fully clean - read the review comment body

**Fully clean** (the bar for standing `mwc` merge and for ARDI/GII session
summaries) requires **both** green CI **and** a substantive clean review on
the PR's **current head SHA** - see
[`Morrison-Lab/ai-config`'s `shared/workflow/fully-clean.md`](https://github.com/Morrison-Lab/ai-config/blob/main/shared/workflow/fully-clean.md).
Green `review / claude-review` plus green `review / require-review` satisfies
criterion 1's review *job* half only.
It is **not** sufficient for criterion 2.

**Before declaring a PR clean, zero findings, or ready to merge**, fetch and
read the latest `@claude` review comment on the thread and confirm all of
the following:

1. **The comment's `created_at` brackets inside the review job that ran on
   the current head commit.**
   Use `created_at`, not `updated_at`.
   Later rounds fold earlier verdict comments and advance `updated_at`
   without editing their bodies; see
   [`review-verdict-pitfalls.md`](https://github.com/Morrison-Lab/ai-config/blob/main/shared/workflow/review-verdict-pitfalls.md)).

2. **The body contains a real `### Verdict` (or `Verdict:`) line** naming
   approval.
   It must not be a stub, a quota skip, or a self-mod skip.

3. **The verdict is not a deferral or refusal.**
   Any of these mean the PR was **not reviewed** and is **not clean**,
   even when both review checks are green:

   - `Deferred - author requested reviewers hold off`
   - `honoring that request and stopping here without conducting`
   - `without conducting the review`
   - No verdict section at all (stub review - gha#185)

4. **Read to the end of the comment and count findings under every heading.**
   Criterion 2's test is the **absence of findings**, not the presence of a
   positive verdict line - a "Ready" verdict above a findings list loses to
   the findings.
   Zero **inline** review threads is not a substitute.
   Deferrals and stubs often post as **top-level** comments only.

**Session-lock claim comments are not a reason to skip review or call a PR
clean.**
Comments such as `Driving this PR to clean - back off until done` or
`paws off until I'm done` (from the `claim-pr` / `ardi` rituals) tell **other
write sessions** not to push in parallel.
They do **not** instruct automated review to stand down.
They do **not** mean a review already ran.
An agent that posted such a claim and then saw green review checks must still
read the review body.
Mistaking the claim for "don't review" produced gha#527:
PR 527 was declared clean with zero findings while the bot posted only
`Deferred - author requested reviewers hold off` and never reviewed the diff.
PR #528 hardens the reviewer prompt and fails that deferral pattern in
`check-review-execution.sh`.
This paragraph is the matching guardrail for **agent sessions** driving
ARDI/GII loops in this repo.

**Read every non-notice check-run annotation on the head before sending it
as final.**
A job can conclude `success` and still carry `warning` or `failure` annotations,
because selftest negative-control steps run with `continue-on-error`,
and `check-pr-fully-clean.py` reads them.
List the head's check runs (all pages), fetch each run's annotations when its
`annotations_count` is above zero, drop the `notice` level, and for each
remaining one either fix it or say why it is not this PR's in the head message.
To separate this PR's annotations from the negative controls `main` already carries,
run ai-config's [`scripts/diff-annotations-vs-base.py`](https://github.com/Morrison-Lab/ai-config/blob/main/scripts/diff-annotations-vs-base.py)
with `--repo Morrison-Lab/gha --base <sha> --head <sha>`,
and trace each difference it reports.
It reads every page of both commits and compares per check-run name.
Do not compare two bare totals:
two one-page reads once differed when both commits had 249 (ai-config#5281).
A deny-form mechanism for owners does not exist: the checker already denies
the head, which is why the runner caught it, so this is the owner-side half.

**Cheap self-check before marking ✅ Clean in a GII summary or invoking
`mwc`:**

```bash
HEAD=$(gh pr view <N> --json headRefOid --jq .headRefOid)
REPO=$(gh repo view --json nameWithOwner --jq .nameWithOwner)
REVIEW_OK=$(gh api "repos/$REPO/commits/$HEAD/check-runs" --paginate \
  --jq '[.check_runs[] | select(.name == "review / claude-review" and .conclusion == "success")] | length')
gh pr view <N> --json comments --jq --arg head "$HEAD" --argjson reviewOk "$REVIEW_OK" '
  if ($reviewOk | tonumber) == 0 then empty
  else
    [.comments[]
     | select(.author.login | test("claude|github-actions"; "i"))
     | select(.body | test("### Verdict|Verdict:"))
     | select(.body | test("Deferred.*hold off|without conducting the review"; "i") | not)
    ] | last | {createdAt, bodyPreview: (.body[:200]), head: $head}
  end'
```

`REVIEW_OK` is zero when no successful `review / claude-review` check ran on
the current head commit, so an empty result means **not clean** even if an
older verdict comment exists on the thread.
An empty `last` or a body matching the deferral patterns above also means **not
clean**.
Re-trigger review (`@claude review` after the in-flight run finishes, or a
no-op push) and read the new comment before merging or advancing the loop.
