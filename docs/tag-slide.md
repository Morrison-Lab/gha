# Standing tag-slide policy

- **Any agent that finishes a gha PR slides this repo's major tag without asking, once the gates below pass.**
  Ezra, 2026-11-20: "never ask me before sliding an infra tag; always just do it"
  ([ai-config#6052](https://github.com/Morrison-Lab/ai-config/issues/6052)).
  This widens the 2026-11-10 grant to the runner thread alone
  ("can we make `slide v3` allowed without needing my permission", gha#1834),
  which replaced the rule that the slide waits for Ezra's typed "slide v3" (gha#1614).
  The thread that merged the PR, or learned it merged, dispatches `slide-major-tag.yml` itself.
  It does not hand the slide to a runner thread or the coordinator, and does not ask anyone.
  Two threads sliding at once are safe:
  each passes the `expected_sha` it checked, the workflow's concurrency group cancels the older run,
  and a run whose `main` has moved refuses rather than tagging an unchecked commit.
  Like the other grants here, it removes the asking and not the judgment;
  the readiness bar and audits below still apply.

- **The slide also runs by itself (gha#2292).**
  `slide-major-tag.yml` runs when a selftest workflow finishes on `main`, and twice an hour.
  `decide_auto_slide.py` slides `main`'s tip only when every check run on it is green or skipped,
  the tag is an ancestor of it, and no PR merged since the tag carries the `hold-slide` label.
  A held run exits green with a notice that says why.
  `secrets-full-scan.yml` runs on `main` every Sunday, so it holds the tag while it runs,
  and after a failure until it is re-run or `main` moves.
  The callee permission audit below still runs before the tag moves, and fails the run on a widening that is not recorded as verified.
  Label a PR `hold-slide` before merging it when its change should wait for callers,
  such as a widened `permissions:` block whose caller PRs are not merged yet;
  the hold lasts until the label is removed.
  The automatic path cannot see a review that is not a check run,
  so the pending-review gate below becomes the label:
  a thread that merges a PR while an independent review of it is still pending labels it `hold-slide` first,
  and removes the label when the review returns clean.
  A thread can still dispatch the slide by hand as described below, and should when it cannot wait.

- **Dispatch with the commit you checked.**
  Pass that commit as `expected_sha`:

  ```bash
  gh workflow run slide-major-tag.yml -R Morrison-Lab/gha --ref main -f expected_sha=<sha>
  ```

  In a cloud session, where a hook denies `gh workflow run`,
  call the GitHub MCP tool `actions_run_trigger` with `method: run_workflow`,
  `workflow_id: slide-major-tag.yml`, `ref: main`,
  and `inputs: {"expected_sha": "<sha>"}` instead.

  The run refuses unless the commit it would tag is that one,
  so a merge that lands between your checks and the dispatch fails the slide
  instead of shipping a commit nobody checked.
  Where you know a gha PR in the serial queue is about to merge, wait for it,
  so its merge does not need a second slide straight after;
  this is advice, not a gate, since `expected_sha` already makes a mid-flight merge fail safe.

- **The readiness bar is the same one `mwc` uses, on the commit being slid.**
  Every check run on that exact commit is green or skipped, with none pending,
  read from the paginated check-runs endpoint rather than `gh pr checks`.
  "Merged work that consumers need" is the motivation, not the gate.
  `slide-major-tag.yml` enforces this bar itself through `audit_slide_readiness.py`,
  which exempts the slide job and three kinds of run that do not test the commit:
  Dependabot updater runs, the site-preview jobs, and the sync-merge job.

- **Require that no independent review on the commits being slid is still pending.**
  And no review this session requested or is waiting on for the PRs that
  introduced those commits is still pending.
  Check runs alone miss reviews that are not check runs, such as an
  independent adversarial review a session dispatched and is waiting on
  (gha#976).
  CI and the review bot can pass on an interim fix while an in-flight review
  catches that the fix addressed a symptom rather than the cause, so hold the
  slide until any requested review returns clean.

- **Green is necessary and not sufficient: check the callee's
  `permissions:` blocks before every slide.**
  `README.md`'s ["Widening permissions is a breaking
  change"](../README.md#widening-permissions-is-a-breaking-change) section is
  the authority and states the rule, the parse-time failure mode, and the
  remedy: prefer a major bump, and where one is disproportionate, find the
  callers and PR the caller-side grant **before** sliding.
  Follow that remedy; this bullet only adds the check that makes it fire,
  because the rule's failure mode is that nobody consults it.

  That is the measured lesson rather than a hypothetical.
  gha#685 recorded the identical incident when gha#638 added `issues: read`
  to `ai-code-review.yml`.
  The rule was written down, with a worked precedent, and gha#830 added
  `checks: read` anyway; every check was green, the slide onto c07f7d45 was
  correct under the readiness bar above, and 17 of the 18 repositories
  pinning that workflow at `@v2` lost review dispatch (gha#831, "Same class
  as #685").
  A green readiness bar is what made it feel safe, so the bar is where the
  check belongs.

  The reason it stays invisible: the callee's own checks all pass, and this
  repo's dogfood caller is typically updated in the same PR, so the one
  repository anyone would check first is immunized against the very
  regression being shipped.
  Widening `permissions:` is one of a family of breaking changes CI cannot
  see, which includes renaming or removing a `workflow_call` input, changing
  an OPTIONAL input's default (a required input's default is unreachable, so
  changing it breaks nobody), making an existing optional input required,
  requiring a new secret, and renaming or removing a JOB --- this repo's own
  reference pages tell consumers to put `review / require-review` and
  `review / require-clean-verdict` in branch protection, so a rename blocks
  every merge in every consumer.

  Before sliding, diff the callees' job `permissions:` blocks against the
  currently-tagged commit.
  Treat an ADDED key, or a WIDENED value --- `read` to `write`, or a whole
  block collapsing to `permissions: write-all`, neither of which adds a key
  and both of which startup-fail a narrower caller just the same --- as a
  stop ---
  meaning go find the callers and PR their grants, not merely eyeball the
  hit.
  Find them per workflow, and run the query BOTH unscoped and owner-scoped,
  taking the union.
  The owner list is hand-maintained and has gone stale before, and a push to
  a caller's file can drop that file out of the code-search index until it
  is reindexed --- measured 2026-09-07, a caller whose matched line had been
  unchanged for six weeks vanished from results after an unrelated edit at
  01:55 PDT, was still absent at 02:24, and was back by 02:53.
  So union the two forms, treat any count as a floor, and re-run after a
  delay when any caller may have been touched recently.
  See [`REVDEPS.md`](../REVDEPS.md) for the measurements and the owner list:

  ```bash
  # Derive the major rather than hard-coding v2: gha#833 cuts a v3.
  # An empty $major here silently widens the search to every tag, pulling in
  # @v1 callers, so assign it first. Measured 2026-09-07 unscoped, the
  # unpinned form returned more hits than the pinned one.
  major=$(git ls-remote --tags origin 'v*.*.*' \
    | sed 's#.*refs/tags/##; s/\^{}$//' \
    | grep -E '^v[0-9]+\.[0-9]+\.[0-9]+$' | sort -V | tail -1 | cut -d. -f1)
  # --limit: a truncated gh search is silent. Re-raise the cap and re-run
  # if the hit count comes back EQUAL to it (see REVDEPS.md). Do not trust a
  # remembered ceiling -- counts move, and the pinned and unpinned forms of
  # the same query return different ones.
  gh search code "Morrison-Lab/gha/.github/workflows/<name>.yml@$major" \
    --json repository,path --limit 100
  # ... and again with --owner for each owner in REVDEPS.md; union the two.
  ```

  ```bash
  major=$(git ls-remote --tags origin 'v*.*.*' \
    | sed 's#.*refs/tags/##; s/\^{}$//' \
    | grep -E '^v[0-9]+\.[0-9]+\.[0-9]+$' | sort -V | tail -1 | cut -d. -f1)
  git fetch -q --tags --force origin main
  # Audit all callee reusable workflows for added keys or widened permissions
  # (parsed YAML per-job set comparison, gha#836):
  python3 .github/workflows/scripts/audit_callee_permissions.py \
    --base-ref "refs/tags/$major" \
    --head-ref FETCH_HEAD \
    --verified-widenings .github/verified-permission-widenings.yml
  ```

  A removed key is fine; additions and widenings break callers.
  `audit_callee_permissions.py` parses reusable workflows (`on: workflow_call`)
  across both commits, comparing effective permissions on each callee job and
  at workflow level (gha#836).
  Unlike shell grep diffs, it does not cry wolf on comment edits or key
  reorderings, catches workflow-level widenings (`write-all`), identifies the
  exact job that widened, and ensures newly added keys are caught cleanly.
  `slide-major-tag.yml` runs this audit directly before advancing the tag.
  Confirm each hit against the two commits before treating it as a stop.

- **Record a widening whose callers all grant it** in
  [`.github/verified-permission-widenings.yml`](../.github/verified-permission-widenings.yml).
  The audit cannot read the callers, so without an entry it stops every later slide,
  even after each caller has the grant (gha#3381).
  An entry passes one change to one permission, for 30 days after its `checked` date.
  Every other widening still fails, and so does a `permissions:` block that a job gains or drops.

  - **Fields:** copy the values from the audit's error message, run without `--verified-widenings`.
    `from` is the level it gives as the old one.
    For a job, that is the highest level that any job of the tagged workflow asked for.
    For a permission that it calls added, `from` is `none`.
    For a change at the workflow level, `job` is `(workflow)`.
  - **Do:** find the callers with the searches above,
    read the permission that each one grants on its default branch, and list them all.
    Add the entry in the pull request that widens the permission when the callers have already changed,
    or in a later one.
    Delete it once the tag carries the change.
  - **Don't:** copy the callers from a pull request description, list a caller whose change is still open,
    or use the `force` input, which also skips the check that every run is green.
  - **Reviewers:** run the searches again, and compare their result with the entry's `callers`.
    A caller that is missing, or that grants less, blocks the pull request.

- **Re-read `main`'s tip immediately before dispatching, and again after.**
  `slide-major-tag.yml` tags `$GITHUB_SHA` --- whatever `main` points at when
  the run executes --- rather than a SHA you nominate.
  The standing `mwc` grant in `CLAUDE.md` means another session may squash-merge while
  you are deciding, so the commit you vetted and the commit that gets tagged
  are not guaranteed to be the same one.
  Confirm afterwards that the tag landed on a commit you actually checked.

- **This matters more here than the wording suggests.**
  Consumers pin the floating tag, so advancing it is what rolls a change out to
  everyone at once --- which is precisely why the slide is gated rather than
  run on every merge: the automatic path slides only a fully green `main`,
  and a `hold-slide` label holds it (gha#2292).
  An unslid tag therefore means merged review-infrastructure fixes reach
  nothing, gha's own PRs included.
  Measured 2026-08-27: gha#674 merged, and all seven then-open PRs stayed
  unreviewable until the tag moved --- each of the seven edits a top-level
  workflow file, which is what the pre-#674 guard skipped on.

- **Verify the slide from the remote, never a local tag.**
  A plain `git fetch --tags` refuses to move an existing tag, so a local
  `git rev-parse` reports the pre-slide SHA and reads exactly like a slide that
  did not happen --- see [Re-running failed jobs cannot verify a tag
  slide](lessons/testing-before-merge.md#re-running-failed-jobs-cannot-verify-a-tag-slide) for the mechanism.
  Derive the tag name rather than hard-coding `v2`: `resolve-major-tag.sh`
  takes it from the latest `vX.Y.Z` tag, so a `v3.0.0` would make this slide
  `v3`.
  Derive it from the REMOTE too, for the same reason the check itself reads the
  remote --- a local `git tag --list` is subject to exactly the staleness this
  bullet is about.
  Note the repo publishes no GitHub Releases, so `gh release list` returns `[]`
  here and cannot be the source:

  ```bash
  major=$(git ls-remote --tags origin 'v*.*.*' \
    | sed 's#.*refs/tags/##; s/\^{}$//' \
    | grep -E '^v[0-9]+\.[0-9]+\.[0-9]+$' | sort -V | tail -1 | cut -d. -f1)
  git ls-remote origin "refs/tags/$major" "refs/tags/$major^{}"
  ```

  Both refspecs, because an annotated tag's bare line is the tag object rather
  than the commit; they agree today only because this workflow writes
  lightweight tags.

- **Say what moved, because a slide is effectively one-way.**
  There is no un-slide workflow: `slide-major-tag.yml` only ever force-moves
  the tag forward to `main`'s tip.
  Reverting means a manual `git push --force` by someone holding
  `contents: write`, and any consumer run that already resolved the tag during
  a bad window cannot be recalled at all.
  So name the old SHA, the new SHA, and which merged PRs the tag now carries
  --- that report is what makes a bad slide *detectable*, which is the most the
  reporting can buy.

- **Do:** (any thread, without waiting to be asked) slide when the
  commit is green, the callees' `permissions:` blocks gained no key and
  widened no value since the tagged commit beyond a recorded widening,
  and consumers need it
  --- then report both SHAs.
- **Don't:** ask Ezra or the coordinator whether to slide, or leave the slide
  to a runner thread; a failing gate is a hold to report, not a question.

- **Don't:** read a green readiness bar as the whole gate; it was green when
  gha#830 shipped the outage.

- **Don't:** read this as covering a release or version bump, another
  repository, or a slide over a commit whose checks you have not read.
