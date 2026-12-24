# Lessons: review dispatch

## Updating a Dependabot PR's branch is what makes it reviewable

The bot-exclusion gate keys on `github.event.sender.type != 'Bot'`
(`.github/workflows/claude-code-review.yml` lines 226, 253, and 512 as of
2026-09-07).
`sender` is the actor whose action triggered the `pull_request` event, not
the PR's author -- so a `synchronize` event fired by a human's API call
carries a human sender even on a PR GitHub still lists as authored by
`app/dependabot`.
That distinction is what makes the update-branch trick work: it does not
change who authored the PR, only who triggered the next synchronize event.

Measured on `Morrison-Lab/gha#838`, 2026-09-07: on head `ca6ce946`,
`review / claude-review` was skipped under the gate above, so no
verdict existed and `scripts/check-pr-fully-clean.py` reported the PR not
fully clean ("No automated review comments or reviews found").
Grep for the right string when reading a log: the check-runs API reports
`conclusion: "skipped"`, while `gh pr checks` renders that same state as
`skipping`.
Running:

```bash
gh api -X PUT repos/Morrison-Lab/gha/pulls/838/update-branch \
  -f expected_head_sha=ca6ce946...
```

produced merge commit `e16986e3`, whose `author.login` is `d-morrison`
(committer `web-flow`).
On that new head, `review / claude-review` ran for real and produced a
clean verdict, and `check-pr-fully-clean.py` exited 0.
The PR merged as `d5a7abba`.

This is what lets a Dependabot PR clear the `mwc` Scope Limit's requirement
for a clean automated review on the current head -- without it, that
requirement's letter forbids merging any Dependabot PR, since the bot
sender never clears the gate above.

- **Do:** update a genuinely-behind Dependabot branch
  (`update-branch`) when its head has never carried a real review, and
  re-check the new head for a clean verdict before merging.

- **Do:** attribute the un-skip to the `sender` field on the triggering
  event, not to any change in the PR's own authorship.

- **Don't:** treat this as a way to force review on an arbitrary bot PR
  whose branch is already current -- `update-branch` only helps when
  the branch is genuinely behind and an update is warranted anyway.

- **Don't:** assume the PR's `author.login` changed; the merge commit's
  `author.login` reads `d-morrison` only because a human triggered the
  update, and Dependabot still owns the PR itself.

## `claude.yml` has four review-dispatch sites, and one is not the composite

Making a consumer's reviewer on-request only is a change to **this** repo, not
to the consumer's caller.
Removing a caller-side trigger stops the caller from starting a run; it does
nothing about the runs `claude.yml` starts on its own once the agent job is
already going.

At `838011e`, `.github/workflows/claude.yml` dispatches
`claude-code-review.yml` from four places:

| line | step | condition |
| --- | --- | --- |
| 1223 | `Dispatch code review` | `steps.review_request.outputs.match == 'true'` |
| 1291 | `Dispatch review for a late @claude review comment` | `steps.late_review_request.outputs.match == 'true'` |
| 1308 | `Dispatch code review after Claude pushed commits` | head SHA changed |
| 1532 | inside `Finalize PR for issue trigger` | none |

The first three call the `.github/actions/dispatch-review` composite.
The **fourth is an inline `gh workflow run "$REVIEW_WF" ... -f pr_number=`**
in the middle of the step that opens or updates the PR for an
issue-triggered run, so it is invisible to anyone enumerating
`uses: .../dispatch-review`, and it carries its own copy of the gha#598
`--ref` logic rather than the composite's.
The last two dispatch under no review-request condition at all, so an input
gating only the request-matched sites leaves a review running on every push
the agent makes and on every issue-triggered PR.

**Enumerate the dispatches from the primitive, never from the composite or
the step names.**
`grep -n 'gh workflow run' .github/workflows/claude.yml
.github/workflows/scripts/dispatch-review.sh` reaches all of them in one
pass; a grep for `dispatch-review` returns three, and reading the step names
returns that same three by a different route, since each composite call sits
under a step named `Dispatch ...` while the inline site sits under
`Finalize PR for issue trigger`.
Both are non-empty and plausible, and both miss the fourth.

- **Do:** derive the dispatch set with `gh workflow run` before proposing any
  gate over it, and say which sites the gate covers.

- **Don't:** count `uses: .../dispatch-review` occurrences, or steps named
  like a dispatch, as the population.

(`Morrison-Lab/gha#778`, 2026-08-31, filed while making `UCD-SERG/shigella`'s
reviewer on-request only in shigella#44 / shigella#46.
That issue was written saying there are three sites and proposing an input
gating one of them, so its stated outcome was not reachable by its own
proposed fix.
Both undercounts were caught by an adversarial review rather than by the
author.)

## `dispatch-review.sh` targets the default branch in two cases, and skips review dispatch in two (gha#921)

Any documentation of the dispatch command has to carry those cases, because
one of them is a trust boundary rather than a convenience.
`.github/workflows/scripts/dispatch-review.sh` routes to the default branch
(substituting `--ref "$DEFAULT_BRANCH"` when known, or omitting `--ref` when
unset --- gha#931) when:

1. `PR_BRANCH` cannot be resolved;
2. `PR_HEAD_REPO` differs from `REPO`, that is, the PR is from a fork
   (gha#289).

It skips review dispatch entirely (exiting 0 without calling `gh workflow run`
and emitting an explanatory notice) when:

1. `detect-pr-workflow-edits.sh` reports the PR edits top-level
   `.github/workflows/*.yml` (gha#598, gha#921);

2. `list-pr-changed-files.sh` cannot produce a complete file set,
   or targets a non-default base branch (a stacked PR, gha#916),
   which sets `FORCE_DEFAULT_BRANCH_WORKFLOWS` and forces the same skip (gha#598, gha#916, gha#921).

The script's own header comment names the two default-branch fallback cases
and the workflow-edits skip case, while omitting the incomplete-file-list skip case ---
so skip case 2 is derivable from the code alone;
read the branches, not only the comment.

Before gha#921, the two skip cases routed to the default branch instead.
Because GitHub Actions attaches check-runs to the workflow run commit SHA,
default-branch dispatches registered on `main` rather than the PR head and
preempted the in-flight `pull_request` review, destroying the only review
whose check-runs could reach the PR head (gha#921).
Skipping dispatch leaves the push-triggered `pull_request` review to evaluate
the PR head with default-branch workflows restored after checkout.
With `--ref` pointing at the PR branch, GitHub executes the PR head's own
unreviewed caller YAML under this repository's model credentials, which is
what gha#598 exists to prevent.
So write the conditional form, or say which case the given form covers, per
[`Morrison-Lab/ai-config`'s `shared/writing/fact-check-prose.md`](https://github.com/Morrison-Lab/ai-config/blob/main/shared/writing/fact-check-prose.md)
("A command written into documentation is a condensation of the code that
builds it").
Having applied the carve-out in a dispatch you just ran is not the same as
having written it down; both acts happened in one session on shigella#46, and
only the first one got it right.
