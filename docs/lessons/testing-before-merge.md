# Lessons: testing before a merge

## A PR fixing claude-code-review.yml (or claude.yml) itself can't self-verify before merge

This repo's own dogfood workflow (`.github/workflows/claude-review.yml`)
calls `Morrison-Lab/gha/.github/workflows/claude-code-review.yml@v2` -- the
**released, floating tag**, not a local `./` ref (unlike `_selftest.yml`'s
handling of brand-new pre-release capabilities; see `docs/notes/workflows.md`).
`.github/workflows/claude-bot.yml` similarly calls
`Morrison-Lab/gha/.github/workflows/claude.yml@v2`. `@v2` only advances to
include a fix once that fix's PR merges to `main` and `slide-major-tag.yml`
runs.

So a PR that fixes a bug **in** either reusable workflow cannot exercise its
own fix via this repo's automatic review or agent dispatch -- every review
(or agent re-dispatch) of that PR runs the **pre-fix** version, and will keep
hitting the exact bug being fixed until after merge. Seeing `review /
claude-review` or `review / require-review` fail on such a PR with the bug's
own signature is expected, not a regression in the diff; don't debug the new
code as the cause. The current workaround is to re-trigger the review (push,
or `@claude review` -- see the race-avoidance note in `review-verdicts.md`) as many times as
needed, or just proceed to merge on the strength of a manual/offline review
once CI's other jobs and a careful read of the diff are clean. (Hit on
gha#201, whose diff fixed `claude-code-review.yml`'s stub-review bug
directly: every review of the PR itself failed with that exact signature --
`is_error:false`, a low `permission_denials_count`, no verdict -- right up
until merge. gha#202 (a different fix, allowlisting `WebFetch`/`Bash(curl:*)`)
hit the identical signature as a bystander while it still edited
`claude-code-review.yml`'s inline `claude_args` block directly, before a
rebase onto #201 relocated that edit into the new `run-claude-review-attempt`
composite action -- confirmed via that run's own execution output:
`permission_denials_count:1`, no verdict. Once `@v2` picked up #201's fix,
both PRs' subsequent reviews went clean.

The `claude.yml` side of this hit on gha#286, fixing gha#285's
`gh workflow run`-without-`--ref` bug: a plain `@claude review` comment on
PR #286 dispatched through `claude-bot.yml`'s `claude.yml@v2` -- the
released, pre-fix tag -- and reproduced the exact #285 symptom live
(the re-dispatched review's check-run landed on `main`'s SHA, not the PR's
head) even though the fix had already been pushed to the PR branch itself.
Not a regression; the same "can't self-verify" gap, one layer up.)

## Re-running *failed jobs* cannot verify a tag slide

The section above ends at the merge; this one covers the step after it.
Once `slide-major-tag.yml` moves `v2`, the obvious way to confirm the fix
reached consumers is to re-run the run that failed.
Which re-run you pick decides whether that works, and the wrong one fails in
a way that looks like the fix itself is broken.

GitHub resolves a `uses:` reusable-workflow reference when the run is first
created and records the resolved commit in the run's `referenced_workflows`.
Whether a re-run reuses that record depends on the mode, per
[GitHub's own docs](https://docs.github.com/en/actions/reference/workflows-and-actions/reusing-workflow-configurations)
("Behavior of reusable workflows when re-running jobs"):

> - Re-running all jobs in a workflow will use the reusable workflow from the
>   specified reference.
> - Re-running failed jobs or a specific job in a workflow will use the
>   reusable workflow from the same commit SHA of the first attempt.

So **Re-run failed jobs**, **Re-run this job**, and their programmatic
equivalents all replay the pre-slide workflow, however long ago the tag
moved.
**Re-run all jobs** re-resolves the reference and does pick the slide up.
The failed-jobs call is spelled differently on every surface, so none of
these is *the* name for it: REST is
`POST /repos/{owner}/{repo}/actions/runs/{run_id}/rerun-failed-jobs`, the CLI
is `gh run rerun --failed`, and the GitHub MCP server's
`actions_run_trigger` takes `method: rerun_failed_jobs`.
Note the docs' own precondition: this only applies where the reference is a
tag or branch rather than a SHA, which is exactly how consumers pin `@v2`.

What makes the stale mode deceptive is that the two layers behave
differently within it.
Composite actions nested *inside* the reusable workflow
(`uses: Morrison-Lab/gha/.github/actions/...@v2`) resolve at
job-preparation time, so those **do** come back at the new tag even on a
failed-jobs re-run.
That mixes new-version composites with the old reusable workflow's logic,
inputs, and defaults -- which reads as "the fix is live and didn't work"
rather than "the fix isn't live".
It also means such a re-run *can* surface a slide whose only substantive
change lives in a composite, so what a failed-jobs re-run cannot verify is
specifically a change to the reusable workflow's own content.

Decide it mechanically instead of inferring it from step output: read
`referenced_workflows[].sha` on the run (`actions_get` `get_workflow_run`)
and compare it against the tag's current commit.

**Read that tag's commit with `git ls-remote`, and do not try to read it off a
plain `git fetch --tags`.**
Sliding a major tag force-moves it, and a plain `git fetch --tags` will not
move an existing local tag, so the one operation this section exists to verify
is the one it cannot perform.

git does say so.
Measured on git 2.43.0 against this repo's own slid `v2`, a plain
`git fetch origin --tags` printed
`! [rejected]        v2         -> v2  (would clobber existing tag)`
on stderr and exited 1.

Both signals are easy to lose, though, and the habits that lose them are
ordinary ones.
`-q` suppresses the message.
Piping the combined output through `tail` can drop it as well, since git prints
ref-update lines in refname order and a slide follows cutting a `vX.Y.Z` that
sorts after `v2`.
And a pipeline reports `tail`'s exit status rather than the fetch's, so `&&`
guards nothing once a pipe is involved.
Measured on a throwaway remote carrying a rejected `v2` beside a newly created
`v2.6.0`:

```text
$ git fetch origin --tags 2>&1 | tail -1 && git rev-parse 'v2^{}'
 * [new tag]         v2.6.0     -> v2.6.0
3dbbb1e95f5026c06799e548b05b820df0573581     # stale, and the chain did not stop
```

So do not reason about which invocation preserves the warning.
Read the tag directly, or force the local update:

```bash
# Ask for both refspecs and take the ^{} line when there is one: an ANNOTATED
# tag's bare line is the tag object's sha rather than the commit. See
# ai-config's memories/git-tags.md. slide-major-tag.yml writes lightweight
# tags, so both forms agree for v1/v2 today.
git ls-remote origin 'refs/tags/v2' 'refs/tags/v2^{}'
git fetch origin --tags --force        # when the local checkout must be updated
```

Comparing two API-derived values sidesteps the question entirely, since
`referenced_workflows[].sha` has no local-staleness failure mode.
(Measured 2026-08-19, minutes after #521 merged and `v2` slid to `3ec11c0`:
`git rev-parse 'v2^{}'` after a `-q` fetch returned the previous `3b09703`,
and that stale read was reported twice as
"the fix has not reached consumers" while `d-morrison/rme` run 32298939967 was
demonstrating the fix working -- that run's `referenced_workflows[].sha` reads
`3ec11c0`, its `claude-review` job's conclusion is `success`, and its
`Run Claude Code Review` step's conclusion is `success` over an inner step
that exited 1, which is #521's `continue-on-error`.
`Morrison-Lab/ai-config`'s `memories/git-tags.md` records the git behavior
itself, and gha#522 is the pointer from here.)
To verify a slide, prefer a **fresh** run -- push a commit, open a PR, or
`workflow_dispatch` -- since it resolves the tag unambiguously and needs no
reasoning about which re-run mode you are in.
"Re-run all jobs" works too; "Re-run failed jobs" never does.

(`UCD-SERG/serodynamics` run 30471653690, 2026-07-29: after `v2` was slid to
c50e847 to pick up #359's `ai-config@Morrison-Lab` retarget, a failed-jobs
re-run failed with the identical
`Failed to install plugin 'ai-config@d-morrison'`.
The job log showed both layers at once -- `INPUT_PLUGINS:
ai-config@d-morrison` from the old reusable workflow, alongside a
`detect-review-request: match=false` line that only exists at c50e847 --
and `referenced_workflows` still read `sha: 6ee996b` on attempt 2.
A dispatched run on a PR branch confirmed the fix immediately.)

## Test changes against a template repo before declaring ready to merge

Before declaring a PR ready to merge -- or reporting a clean / ready-for-merge
verdict -- for a change in this repo (`gha`) that touches a GitHub Action or a
component action/workflow, test that change against one of the lab's template
repos.

Running the unit tests or `_selftest.yml` in `gha` alone is not sufficient for
such a change, because `_selftest.yml` exercises local composites and throwaway
fixtures rather than the full downstream project structures -- an R package's
vignettes, a Quarto site build -- that pin the `@v2` reusable workflows.
Instead, point a template repo's `uses:` at the PR's branch or SHA and confirm
the workflow succeeds there:

- **`rpt`** ([`Morrison-Lab/rpt`](https://github.com/Morrison-Lab/rpt)) -- R package template
- **`qwt`** ([`Morrison-Lab/qwt`](https://github.com/Morrison-Lab/qwt)) -- Quarto website template
- **`qbt`** ([`Morrison-Lab/qbt`](https://github.com/Morrison-Lab/qbt)) -- Quarto book template
- **`qmt`** ([`Morrison-Lab/qmt`](https://github.com/Morrison-Lab/qmt)) -- Quarto manuscript template

Repointing the template's top-level `uses:` exercises a change to a reusable
workflow's own YAML, but not a change to a **composite action**
(`.github/actions/<x>/`, where most of this repo's capabilities live).
A reusable workflow pins its internal composite calls to a literal `@v2`
(e.g. `claude-code-review.yml` has ~10 such `uses: .../actions/<x>@v2` sites),
and those resolve at job-preparation time from the released tag regardless of
the ref the parent workflow file was fetched from (see [Re-running *failed jobs*
cannot verify a tag slide](#re-running-failed-jobs-cannot-verify-a-tag-slide)).
So a template test of a composite-only change passes vacuously against the old
released code.
To exercise a composite change, also repoint the nested `@v2` refs to the PR
branch on the branch-pinned reusable workflow, or invoke the composite directly.

A PR fixing a reusable **review** workflow (`claude-code-review.yml` or
`claude.yml`) used to abort template tests at the action's OIDC
workflow-content check
(confirmed empirically 2026-08-05 via a throwaway dispatched review;
the failure surfaces as a fast `no execution output`, not a literal `401`).
`run-claude-review-attempt` now forwards `github_token` (gha#580),
which skips that exchange and its content check.
What still blocks dogfood review of such a PR in *this* repo is the
caller-side `self_mod` skip:
it fires when the PR edits the caller stub, and on `workflow_dispatch`
when any top-level workflow YAML is in the diff.
Fall back to the manual/offline path in
[A PR fixing claude-code-review.yml (or claude.yml) itself can't self-verify before merge](#a-pr-fixing-claude-code-reviewyml-or-claudeyml-itself-cant-self-verify-before-merge),
or give the action a `github_token` override that skips the OIDC exchange
(wired on the gha#598 workflow-fallback path in `run-claude-review-attempt`).
