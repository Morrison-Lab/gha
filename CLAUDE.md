# CLAUDE.md

Guidance for Claude Code when working in this repository.

## Memory storage policy

- Persist standing notes and memories only in repo-tracked files
  (via commits/PRs); do not save them to non-repo local paths.

## Standing merge policy (`mwc`)

- **Standing `mwc` is active by default in `Morrison-Lab/gha`**: AI agent
  sessions working in this repository have standing permission to squash-merge
  pull requests once they reach **fully clean** (all CI checks green and zero
  outstanding review findings), unless explicitly instructed otherwise for a
  specific PR or session.

## Standing tag-slide policy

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
  The callee permission audit below still runs before the tag moves, and fails the run on a widening.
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
  which exempts Dependabot updater runs and the site-preview jobs (neither tests the commit) and the slide job.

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
  change"](README.md#widening-permissions-is-a-breaking-change) section is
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
  See [`REVDEPS.md`](REVDEPS.md) for the measurements and the owner list:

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
    --head-ref FETCH_HEAD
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

- **Re-read `main`'s tip immediately before dispatching, and again after.**
  `slide-major-tag.yml` tags `$GITHUB_SHA` --- whatever `main` points at when
  the run executes --- rather than a SHA you nominate.
  The standing `mwc` grant above means another session may squash-merge while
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
  slide](#re-running-failed-jobs-cannot-verify-a-tag-slide) for the mechanism.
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
  widened no value since the tagged commit, and consumers need it
  --- then report both SHAs.
- **Don't:** ask Ezra or the coordinator whether to slide, or leave the slide
  to a runner thread; a failing gate is a hold to report, not a question.

- **Don't:** read a green readiness bar as the whole gate; it was green when
  gha#830 shipped the outage.

- **Don't:** read this as covering a release or version bump, another
  repository, or a slide over a commit whose checks you have not read.

## Standing checkout fast-forward policy

- **Fast-forwarding the runners' gha checkout is a standing grant**: AI agent
  sessions may run `git pull --ff-only origin main` in
  `~/Documents/GitHub/gha` on every self-hosted runner host (over ssh when the
  host is not the one the session runs on), without asking first
  (user directive, Ezra, 2026-11-07: "record permanent permission to fast
  forward gha", gha#1588).
  The runners read their hook scripts (`check-runner-disk.sh`,
  `wait-runner-capacity.sh`, `prune-runner-workdir.sh`) from that checkout, so a
  merged hook fix only takes effect once the checkout is fast-forwarded.
  Like the grants above, it removes the *asking* and not the judgment.

- **Limits.**
  Fast-forward only: stop and report, instead of resolving it, when a
  checkout has local commits, a diverged branch, or changes to tracked files.
  Untracked leftovers (an `.nfs...` lock file, for example) are left alone.
  Report the before and after SHA for each host.

- **Don't:** read this as covering the `v3` tag slide (that has its own policy
  above), merging a pull request (a merge still needs the user's own `mwc` or
  merge words), a pull in any other repository, or anything but a fast-forward.
  The auto-mode classifier may still ask for the user's typed words the first
  time in a session; this grant records the user's standing intent, so cite
  it, and do not retry past a denial.

## About this repo

Central, reusable GitHub Actions for `d-morrison` / `UCD-SERG` / `ucdavis` R-package
and Quarto repositories (see [`README.md`](README.md)). Each capability ships as a
composite action plus a `workflow_call` reusable workflow. Consumers pin the
major tag each capability's own reference page documents (`@v1` for most,
`@v2` for `request-dependabot-review`, `sync-upstream`,
`report-failure`, `gemini`,
`gemini-code-review`, `antigravity-code-review`, `cursor-code-review`, `ai-code-review`, `bump-dev-version`,
`small-model-agent`, `claude-manage-project`, and
`check-code-similarity` -- see
the Versioning section
of `README.md`).
`@v1` was frozen at the pre-`2.0.0` snapshot and has picked up no fixes since,
which is why the capabilities above moved to `@v2`,
while `opposition-research`, `pr-ci-watchdog`, `report-main-failure`, `triage-backlog`, `check-dependency-updates`,
`check-duplicate-roxygen`, `check-math-definitions`,
`check-merge-drops`, `check-repo-hygiene`,
`check-quarto-website`, `check-quarto-book`,
`check-quarto-manuscript`, `check-quarto-links`,
`check-source-overlap`, `check-cross-site-links`,
`check-quarto-prose`, `check-orphaned-images`, `check-r-package`,
`check-python-package`, `check-typed-output`,
`check-informal-definitions`, `check-literal-math-letters`, `check-wikipedia-further-reading`, `check-redundant-citations`, `check-self-credits`, `check-one-div-per-subfile`, `check-geometric-figures`, `check-heading-levels`, `check-heading-titles`, `check-result-titles`, `check-title-references`, `check-self-reference`, `check-page-length`, `check-heading-siblings`, `check-figure-placement`, `check-div-ids`, `check-code-messages`, `check-multipart-exercises`, `check-rubric-checklists`, `check-python-qmd-chunks`, `check-single-ask-parts`, `check-split-solutions`, `check-restated-results`, `check-results-in-remarks`, `check-result-definition-links`, `check-corollary-sources`, `check-definition-expectation`, `check-extracted-lemmas`, `check-definition-equations`, `check-hybrid-sentences`, `check-joined-clauses`, `check-back-references`, `check-inline-examples`, `check-equation-runs`, `check-hardcoded-values`, `check-nested-resource-callouts`, `check-format-output-files`, `check-def-title-synonyms`, `check-def-wiktionary`, `check-bare-yes-no`, `check-code-fold`, `check-base-r-tabs`, `check-serial-comma`, `check-exercise-background`, `check-exercise-question-paragraph`, `check-removed-content`, `check-source-credits`, `check-exercise-ends-with-task`, `check-key-equations-displayed`, `check-note-sheet-rows`, `check-definite-antecedents`, `check-iterate-subscripts`, `check-ball-neighborhoods`, `check-index-parens`, `check-number-sets`, `check-raw-operatorname`, `check-coef-subscripts`, `check-nav-sync`, `check-errata-label`, `check-bare-mid`, `check-recall-links`, `check-undefined-notation`, `check-mixed-macro-forms`, `check-prose-symbols`, `check-precedence-parens`, `check-double-inequalities`, `check-prose-math-relations`, `check-r-head`, `check-language-suffix-names`, `check-term-links`, `check-dependency-graph`, `check-paired-file-change`, `annotation-gate`, `annotation-gate-run`, `check-local-macros`, `check-fform-paren`, `check-macro-expansions`, `check-write-idiom`, `check-avoided-words`, `check-proof-statements`, `check-gradient-lhs`, `check-equation-renders`, `cleanup-pr-previews`, `student-qmd`, `summary`, `check-caller-permissions`, `check-exm-figures`, `check-lab-exposition`, `check-contour-3d`, `check-static-figures`, `check-function-graphs`, `check-axis-titles`, `check-visualization-figures`, `check-tree-lists`, `check-outtakes-duplicates`, `check-duplicate-definitions`, `check-search-shortcut`, `check-self-contained-captions`, `check-def-commentary`, `check-unexplained-contrasts`, `check-unexplained-choices`, `check-solution-citations`, `check-exercise-before-result`, `check-pr-size`, `check-pr-concerns`, `check-tautological-equations`, `check-double-transposes`, `check-citation-authors`, `check-swallowed-citations`, `check-citation-locators`, `check-chunk-options`, `check-ojs-blocks`, `check-list-markers`, `check-example-placement`, `check-table-captions`, `check-nested-python-calls`, `check-legend-position`, `check-simulated-data`, `check-page-figures`, `check-citation-placement`, `check-template-identity`, `check-generated-files`, `check-lone-subfloats`, `check-stub-sections`, `check-bitmap-figures`, `check-equation-labels`, `check-figure-alt-text`, `check-figure-keys`, `check-forward-crossrefs`, `check-submodule-includes`, `check-orphaned-submodules`, `check-sources-record`, `check-csv-width`, `check-answer-space`, `check-derivations`, `check-slide-overflow`, `check-accessibility`, `content-checks`, `cancel-superseded`, `pkgdown`,
`update-quarto-extensions`, `update-snapshots`, and the action-only `landing-page`
only ever shipped at `@v3` (or moved to `@v3` for `altdoc-multiversion-docs`, `check-ai-tells`, `check-bibliography-dois`, `check-extra`, `check-formatting`, `check-junk-files`, `check-links`, `check-new-line-breaks`, `check-news`, `check-non-standard-chars`, `check-one-function-per-file`, `check-phi`, `check-secrets`, `check-typos`, `claude`, `claude-code-review`, `lint-changed-files`, `lint-changed-lines`, `lint-markdown`, `lint-qmd`, `lint-workflows`, `lint-yaml`, `opencode-code-review`, `preview`, `preview-deploy`, `quarto-publish`, `r-cmd-check`, `spellcheck`, `test-coverage`, `version-check`,
`check-equation-renders`, `cleanup-pr-previews`, `summary`, `sync-shared-fragments`, and `update-snapshots`).
`v2` last moved on 2026-11-11 and only `v3` moves now, so a stub that shows an input added since then pins `@v3`;
`audit_capability_versioning_docs.py` fails a stub or reference page that shows an input its frozen tag lacks (gha#2367).

### Adding a new check

Model a new diff-scoped check on `check-exm-figures` or `check-tree-lists` (composite action, script, tests, reusable workflow, example stub, reference page).
A new check also has to appear in these lists, or CI fails (gha#1264):

- the read-only capability list in `README.md`
  (`website/permissions.qmd` inserts one generated from the workflows' `permissions:` blocks, gha#1862);
- the `@v3` lists in `CLAUDE.md` and `README.md` (two), and the table row in `README.md`
  (`website/versioning.qmd` and `website/workflows.qmd` insert lists and the catalog table generated from the example stubs,
  the workflows, and the reference pages at render time, gha#1862);
- `website/_quarto.yml`, a `changelog.d/` fragment, and a selftest job.
  A content check's job goes in `.github/workflows/_selftest-content-checks.yml`,
  split out of `.github/workflows/_selftest.yml` when that file passed GitHub's 500 KB workflow file limit,
  which stopped every run of it (gha#1863).
  Keep each file under the limit, and split again rather than grow one past it.

Give the example stub `permissions: {}` for the workflow and the called workflow's own grant on the job, usually `contents: read`.
A stub that states none fails zizmor in every repository that copies it (gha#2005),
and `audit_example_stubs.py` fails it here.
A diff-scoped check's stub has no `push` trigger, because a push has no base and the run only skips,
and it sets `whole-tree: ${{ github.event_name == 'workflow_dispatch' }}`, so a manual run scans everything.
Show the same block on the reference page.
`audit_example_stubs.py` fails either trigger when it would only skip (gha#2583).

Put the job's fixture in a `_ci-<name>/` directory, and give each step that sets `whole-tree: 'true'`
`globs: '_ci-<name>/**'` (or `paths`, where that is the input).
Without the limit the check also reads this repository's own files and annotates them on every pull request (gha#2567).
A step that scans the whole tree on purpose says so inside the step, as in `# whole-tree-ok: <reason>`.
`audit_selftest_scope.py` fails a step with neither, in the `lint-checkout-tokens` job,
and does not count a pattern such as `*.qmd`, which matches in any directory.
It cannot judge a check with no `globs` or `paths` input, or one that scans the whole tree with no `whole-tree` input
(such as `check-typed-output` or `check-quarto-links`), so reviewers read those steps by hand.
Reviewers: check that the reason is about this repository's own files, not about the fixture.

`.github/dependabot.yml` covers every `check-*` directory by glob, so a check named `check-...` needs no line there.
A capability with another name and an external `uses:` still does.

A check with no caller does not run, so the PR that adds a check also files its wiring issue (gha#1606).
The issue lists the `v3` slide (the thread that merged the check slides it) and one caller PR per notes repo, copied from the example stub, opened after the slide.
The thread that adds the check opens the caller PRs for its own project's repositories itself, after the slide,
and leaves only other projects' repositories to the issue (ai-config `skills/post-merge/SKILL.md`).
Until the slide, a caller PR pinned at `@v3` fails `check-caller-permissions` with a 404, because the new workflow does not exist at that tag yet.
A run that failed that way at startup cannot be re-run after the slide:
the rerun endpoint answers 403 "This workflow run cannot be retried"
(measured 2026-11-19 on [pds run 44626577900](https://github.com/Morrison-Lab/pds/actions/runs/44626577900), a gha#2135 caller).
The agent rules forbid an empty commit or a close and reopen to kick CI,
so open the caller PRs after the slide, or plan a real follow-up commit for each.
In lds, a new caller workflow must also be listed under `workflows:` in `annotation-gate.yml`, or `check-orphans` fails.
A psw PR that states the check's rule and links its reference page fails psw's `link-checker` with a 404 until this PR merges and the site publishes the page,
so open it with an alert naming this PR as the one to merge first, and re-run its link check after the merge (psw#736).
sds uses `workflows: ["*"]`.
The pds, mds, and mcs repos have no gate.

Ship a new check in one PR, with every piece above.
A stack that splits it to fit the push size cap fails review on each partial part,
and a part that adds the workflow before the README list fails `lint-qmd` (gha#2182, folded into gha#2184).
Cite an issue in a private repository, such as Morrison-Lab/lds, as text rather than a link:
`links / link-checker` gets a 404 for it.
Run `bash .github/workflows/scripts/check-diff-scoped.sh origin/main` before the first push,
since `serial-comma` reads the new docs too.
A synthetic email address in a test needs a `# phi-allow` comment.
`lint-qmd` fails a prose line with whitespace after column 80 (MD013), and the lists of check names in `website/*.qmd` are where a new check hits it.
Wrap prose lines at a comma.
Table rows and code fences are exempt, so leave them alone.
Run `LINT_QMD_GLOBS='*.qmd' LINT_QMD_MAX_LINE_LENGTH=80 node lint-qmd/run_lint_qmd.mjs` before the first push (gha#2048).
In a fresh clone it needs `npm install` in `lint-qmd/` first, or it stops on a missing markdownlint package.
Write a math example in the docs as a code span (`` `$x$` ``), never bare `$x$`:
`check-literal-math-letters` reads the reference page and CLAUDE.md, and flags each literal letter (gha#2304 cost a commit).
`check-diff-scoped.sh` does not run `check-term-links`, which CI's `term-links` job runs on the new reference page.
It reads a bold list label, such as a form the check flags, as a term with no definition div,
so write list labels in plain text.
Run `TERM_LINKS_BASE_REF=origin/main TERM_LINKS_GLOBS='*.qmd' TERM_LINKS_FAIL=true python3 check-term-links/check-term-links.py` before the first push (gha#2225).
For a change to `website/` pages, also run these two before the push, since `check-diff-scoped.sh` does not (gha#2766):
`ODA_BASE_REF=origin/main ODA_GLOBS='*.qmd' ODA_FAIL=true python3 check-definite-antecedents/check-definite-antecedents.py` and
`CHS_BASE_REF=origin/main CHS_FAIL=true CHS_LONE=true python3 check-heading-siblings/check-heading-siblings.py`.
On those pages, write an example chunk as `{{r}}`, not `{r}`, even inside a longer fence:
Quarto takes a line that opens an R chunk as a reason to run knitr, and the site's build has no R.
When a check fails within seconds, read its `##[error]` lines with a log tail of 120 lines or more before calling it an infrastructure failure.

### Layout

- `conductor/` -- A pure-documentation top-level directory holding the Morrison-Lab "Conductor" orchestration tool scaffold (internal tooling for AI-agent workflow management).
  It contains no reusable workflows or composite actions;
  it is a repository of markdown templates (`workflow.md`, `plan.md`, `product.md`) used by agents operating in this repository to track complex implementation tracks.
  Note that `conductor/archive/*/plan.md` files hold historical tracking data for completed tracks, and their cited commit SHAs may reflect divergence from `main` due to out-of-band delivery.

- Per-capability composite-action directories at the repo root, each with an
  `action.yml` and, for R/Python capabilities, a language-specific helper
  script -- e.g. `check-bibliography-dois/` (R), `check-extra/` (R), `check-non-standard-chars/`,
  `check-phi/`, and `check-new-line-breaks/` (Python; it imports
  `check-common/diffscope.py` for its git calls, path decoding, and
  path-ignore helpers, so a copy of the script needs that directory beside it;
  it keeps its own diff parser, which counts deleted lines as a multiset for
  the moved-content exemption, and its own boolean flag reader, which warns
  on a value other than `true` or `false`;
  `check-new-line-breaks` mirrors `check-phi`'s diff-scoped-by-`base-ref` pattern, but skips the check
  entirely rather than falling back to a whole-tree scan when the diff can't
  be computed, since a whole-tree scan here would reflag a corpus's
  pre-existing long-line drift, which is exactly what the diff-scoping
  exists to avoid; since gha#684 an added line whose exact text was also
  deleted in the same diff is exempted as moved-not-new, so a file split
  does not reflag relocated content either).
  `check-typed-output/` (Python, gha#959) reuses that diff-scoping --
  merge-base anchor, skip-not-fallback, moved-not-new exemption,
  working-tree-aware local runs -- but only on request (`diff-scoped`).
  The exemption matches a finding's whole span as one contiguous deleted
  run (for an output block, from the code fence it follows), not line by
  line, because a printed value such as `1` or `TRUE` collides with
  unrelated deletions far more often than a prose sentence does.
  Its default is not diff-scoped:
  it is a whole-tree scan, warn-only, because measuring how much
  typed output a corpus carries is half of what it is for, and a warning
  over legacy occurrences reddens nothing.
  `check-informal-definitions/` (Python, gha#970) flags technical concepts
  defined in running prose rather than in formal Quarto definition divs
  (`::: {#def-...}`).
  Like `check-typed-output/`, it supports both whole-tree
  and diff-scoped modes, defaulting to whole-tree and warn-only (`fail: false`).
  `check-literal-math-letters/` (Python, stdlib only, gha#1077 check 1) flags
  a standalone Latin letter or a Greek letter in `.qmd`/`.md`/`.Rmd` math,
  where a semantic macro from `Morrison-Lab/macros` belongs.
  It takes `check-new-line-breaks`'s diff model rather than
  `check-informal-definitions`'s default of a whole-tree scan:
  only lines a PR adds are reported, an added line whose exact text was also
  deleted in the diff counts as moved, and a missing or unresolvable `base-ref`
  skips with a warning instead of widening to the whole tree, which would
  reflag every letter the corpus already carries.
  `whole-tree: true` asks for that scan on purpose, to measure a corpus.
  It differs from `check-new-line-breaks` in two ways.
  It is warn-only by default (`fail: false`), and it diffs the merge base
  against the working tree in one `git diff`, so a staged edit is examined
  without the three-way `NLB_SCOPE` machinery.
  It takes its git, diff, and file helpers from `check-common/diffscope.py`
  and its code-span masking from `check-common/mdmask.py` (gha#1856),
  so keep `check-common` beside it.
  The whole file is parsed and only findings on added lines are kept, because
  a display block opens on one line and its letters sit on a later one.
  The skip rules are the check's whole judgment, so each has a guard:
  code fences and spans, HTML comments, front matter, text-like command
  arguments (`\text`, `\operatorname`, `\mathrm`; `\mathbb` too, since
  `check-raw-math` covers it), `.notation` divs, and macro-definition spans.
  The suggested macros (`\outvar`, `\predvar`, `\param`, ...) are a short table
  verified against `Morrison-Lab/macros`' `macros.qmd` and
  `interpretations.tsv`, and are worded conditionally ("if this is the outcome
  variable"), since a letter alone does not say what it names.
  With `macros-file` set, `load_macros` replaces that table by every macro in the file that prints the letter (aliases followed, deprecated ones left out), with its meaning from the `interpretations.tsv` beside it (gha#2562).
  `operators` names capital letters whose use as an operator, such as `H(p, q)`, is flagged in every mode, with the macros that print that operator in blackboard bold (gha#2538).
  Check 2 of the issue, macros defined outside the macros repository, is
  `check-local-macros/`, described next.
  `check-local-macros/` (Python, stdlib only, gha#1077 check 2) flags a macro
  definition command (`\newcommand`, `\def`, `\DeclareMathOperator` and the
  rest) on a line a PR adds, in `.qmd`/`.Rmd`/`.md`/`.tex`/`.sty`/`.cls`/`.html`,
  because new macros belong in `Morrison-Lab/macros`.
  It uses `check-literal-math-letters`'s diff model (added lines only, moved
  lines exempt, skip-not-fall-back, warn-only by default),
  taking its git, diff, and file helpers from `check-common/diffscope.py` and its Markdown masking from `check-common/mdmask.py` (gha#1856).
  It differs in what it skips: a code fence is skipped unless its language is
  `tex`, `latex` or a raw `{=tex}`/`{=latex}`/`{=html}` block, because that is
  where a Quarto page keeps definitions.
  An override file (`macros-override.*` by default) may redefine only a macro
  the library defines; the library's names come from the files in `library`,
  and with none given the override files are reported as unchecked rather than
  treated as clean.
  `check-typos/` (Python wrapping the crate-ci/typos CLI) uses that same
  skip-not-fallback for misspellings: a whole-tree first run would reflag
  every known misspelling the corpus already carries, and unknown jargon
  is not an error, so there is no `inst/WORDLIST` to grow into the way
  `spellcheck.yml` does.
  `check-quarto-prose/` (Python, stdlib only) takes `check-typos`'s base-ref
  model for a prose rule set rather than a wrapped binary: skip when there is
  no base-ref or the ref is unreachable, `all` for the whole tree, and a
  finding is in scope when any line of its span is a line the diff adds.
  It has two rules.
  `notes-div-content` tracks div nesting by colon-run length, so a longer
  closing fence ends an unclosed inner div, and a theorem-like div after
  the notes div closed is not read as inside it.
  `banned-idiom` matches a phrase list (`banned-idioms.txt`, or the
  `idioms-file` input) against text in which every unscanned region has been
  replaced by a placeholder character of the same length, so line numbers
  survive and no phrase can match through a code span or math.
  A trailing `*` on a list word matches the rest of that word, so the list
  spells out inflections of stems like "dive" and "pan" that would also match
  "diverges" and "panels".
  A line break inside a phrase is allowed but a blank line is not.
  A diff-scoped run reads files from `HEAD`, not the working tree, and lines
  are counted by newline alone, as git counts them.
  `check-formatting/` wraps `posit-dev/setup-air` and
  `air format --check -- <path>`.
  It has no helper script: Air is a Rust binary, so there is no R
  session.
  Whole-tree (not diff-scoped): the check is check-only, and consumers
  opt in with their own reformat commit, so a first run going red on an
  unformatted tree is the intended adoption cost rather than
  pre-existing drift to tolerate.
  `check-merge-drops/` (Python) is scoped to the **merge commits** in a
  range rather than to a diff: for each merge it compares what either
  parent added since the merge base against the merge's whole tree, so it
  finds content a conflict resolution dropped, which no check reading only
  the current tree can see (gha#958).
  Warn-only by default, since a merge may legitimately drop a line the other
  side superseded.
  `check-junk-files/` (shell) is a third scoping: it scans neither the diff nor
  the history but the **index** (`git ls-files -i -c -X`), for tracked
  operating-system and editor detritus.
  Diff-scoping is wrong here for the
  opposite reason it is right for `check-new-line-breaks`: a `.DS_Store`
  committed long ago is still a live defect rather than pre-existing drift to
  tolerate, and clearing it costs one command.
  It passes no
  `--exclude-standard`, so a file the caller force-added despite its own
  `.gitignore` is not second-guessed, and its `paths-ignore` becomes git
  **pathspec** exclusions rather than gitignore `!` lines -- negation is
  matched per pattern against the full path, so `!vendor/` re-includes
  `vendor/.DS_Store` not at all and would exempt nothing silently (verified
  against git 2.50.1, both directions).
  Its `patterns` default is deliberately
  the set `usethis::git_vaccinate()` writes (read from `r-lib/usethis`'s own
  `git_ignore_lines`, not from the rendered reference page), plus `._*`,
  `Thumbs.db`, and `desktop.ini`, which vaccination does not cover -- so the
  remedy the failure recommends is never narrower than the check's own scope,
  and the gap is stated rather than left silent.
  `check-code-similarity/` (Python wrapping the JPlag jar) is scoped
  differently again from all of these: neither the diff, the index, nor the
  history, but a **caller-supplied corpus**.
  It compares one root of submissions against another, where JPlag treats each
  child directory as one submission --- so the population is whatever the
  caller assembled, and a root of loose files is refused rather than compared
  against nothing.
  Diff-scoping would be actively wrong here, since a copied file the current
  PR never touched is exactly what the check exists to find.
  JPlag was chosen over MOSS because it computes locally, where MOSS submits
  source to Stanford's servers, and over Dolos because R is not among Dolos's
  default tree-sitter parsers.
  The jar is pinned by version **and** SHA-256, since the tool reads every
  line of the caller's source; a mismatch refuses to run, and deletes the file
  only when it came from our own cache rather than from the `jar` input.
  That input exists so the distinction is reachable through the action rather
  than only through the script --- review caught the prose describing a
  caller-facing feature that, at the time, only a direct script call could use.
  `check-secrets/` (shell) is the deliberate counter-example to that pattern:
  it is the one check that scans **history** rather than a diff,
  because a secret committed and later removed stays fetchable through the
  API,
  so diff-scoping would miss the case the capability exists for.
  It refuses a shallow clone rather than reporting a partial scan clean,
  and it wraps the MIT gitleaks CLI rather than
  `gitleaks/gitleaks-action`,
  which is proprietary and needs a paid licence for organization accounts.
  `check-links/` bundles `lychee.default.toml`;
  `check-quarto-links/` (Python, gha#960) exists because `check-links` cannot
  do its job: lychee picks a parser by extension and reads a `.qmd` as plain
  text, so a relative `[x](renamed.qmd)` is never extracted (lychee 0.24.2,
  measured 2026-09-28), while Quarto only warns about it.
  It is whole-tree like `check-junk-files`, and include-aware:
  a link in a `{{< include >}}`d subfile must resolve from the directory of
  every top-level page that renders it (nested includes resolve from the
  top-level page, as `student-qmd` measured), and an unincluded
  `_`-prefixed file is skipped, since there is no directory to resolve its
  links from;
  `check-orphaned-images/` (Python, gha#960) matches image FILE NAMES rather
  than resolved paths, because resolving every YAML, Lua and CSS reference is
  what a render does, and is warn-only by default for the same reason:
  a name search cannot see a computed name;
  `check-one-function-per-file/` bundles the composite action, parser script, and pytest suite for enforcing single function definitions per file;
  `check-duplicate-roxygen/` bundles the composite action, parser script, and pytest suite for detecting duplicate roxygen documentation and recommending consolidation via `@inheritParams` or `@inheritDotParams`;
  `check-informal-definitions/` bundles the composite action, parser script, and pytest suite for detecting informal technical definitions in Quarto prose;
  `check-literal-math-letters/` bundles the composite action, stdlib-only parser script, and pytest suite for flagging literal Latin and Greek letters in math;
  `check-wikipedia-further-reading/` (Python, stdlib only, gha#1093) bundles the composite action, script, and pytest suite for flagging a Wikipedia citation or link in a Further reading list item;
  it copies `check-literal-math-letters/`'s diff model (added lines only, moved lines exempt, skip-not-fall-back) but blocks by default (`fail: true`),
  and takes its git, diff, and file helpers from `check-common/diffscope.py` (gha#1856), so keep `check-common` beside it;
  `check-redundant-citations/` (Python, stdlib only, gha#1105) bundles the composite action, script, and pytest suite
  for flagging a source cited twice, with the same locator, in one div or passage;
  it takes the same diff model and is warn-only by default (`fail: false`), because the same key twice is sometimes right,
  and takes its git and file helpers from `check-common/diffscope.py` (gha#1856) and its diff parser from `check-write-idiom`'s engine, so keep both directories beside it;
  `check-self-credits/` (Python, stdlib only, gha#1076) bundles the composite action, script, and pytest suite
  for flagging a formal credit to the group's own work: a citation of a bibliography entry the consumer marks as own,
  or a credit phrase ("adapted from", a `Source:` line or div) in the same paragraph as an own site or name;
  the consumer lists its own `urls`, `names`, `authors`, `keys` and `allow-keys` in `.github/own-works.yml`,
  so credits to outside people never match and a link for further reading is never flagged;
  it takes the same diff model and is warn-only by default (`fail: false`);
  `check-multipart-exercises/` (Python, stdlib only, gha#1156) bundles the composite action, script, and pytest suite
  for failing a PR that adds or revises an `exr-` div holding more than one part (list items in one marker style, or inline "(a) first, (b) second");
  it takes the same diff model, but a touched exercise is judged whole and it blocks by default (`fail: true`);
  `check-rubric-checklists/` (Python, stdlib only) bundles the composite action, script, and pytest suite
  for flagging a grading rubric (a line opening with `Grading`, `Rubric`, `Marking scheme` or `Mark scheme`) whose block holds no `- [ ]` task-list item;
  it takes the same diff model and is warn-only by default (`fail: false`),
  because Ezra's rule (2026-10-26) is that *most* STEM rubrics are checklists, not all;
  `check-single-ask-parts/` (Python, stdlib only, gha#1278) bundles the composite action, script, and pytest suite
  for flagging a part of an exercise div (`#exr-`), meaning a list item or paragraph outside its `.sol` div, that holds two or more imperative asks;
  it takes the same diff model and is warn-only by default (`fail: false`) because it is a heuristic (Ezra, 2026-10-27);
  `check-note-sheet-rows/` (Python, stdlib only, gha#1164) bundles the composite action, script, and pytest suite
  for flagging a note-sheet table row that holds more than one concept: notation in a label, a label joining two concepts, or two formulas in one cell.
  It takes the same diff model as `check-one-div-per-subfile/`.
  The one-concept rules are warn-only by default (`fail: false`).
  Two prose rules always fail, whatever `fail` says (gha#1201): a sentence label or words outside math in a formula cell, and any paragraph outside a table, an inline list included.
  They are the one deterministic exception to the warn-only default, because the lab's note-sheet rule is no prose and only tables or bullets for lists (Ezra, 2026-10-23);
  a label ending in `, ... form`, `version` or `case` names one concept in a second form and is allowed;
  `check-one-div-per-subfile/` (Python, stdlib only, gha#1092) bundles the composite action, script, and pytest suite
  for flagging a `_subfiles/_*.qmd` file that holds more than one top-level fenced div when a PR adds a line to it.
  It takes the same diff model, but a touched file is judged whole, because a div opens far above the line that changed,
  and it is warn-only by default (`fail: false`), since the layout predates the rule and the rename sweep is separate work.
  Nested divs, `rem-source-` remarks, blockquoted divs, HTML comments and `include` shortcodes do not count,
  any `_*.qmd` under a `_subfiles` directory is a subfile (the name form is not checked),
  and a touched subfile with an unclosed div, code fence or HTML comment is reported too (an error under `fail`);
  `check-term-links/` (Python, stdlib only, gha#1078) bundles the composite action, script, and pytest suite
  for flagging a defined term whose first use in a div, or in each section, outside divs, is not linked to its definition,
  and a bold term no definition div covers.
  It learns its terms from the scanned files (`#def-` div titles and bold terms, and the text of links to `#def-` anchors),
  reports only added lines,
  and skips when there is no base to diff against, like `check-literal-math-letters/`.
  Its `link-terms.py` writes the links the check asks for, loading the check by path so it links exactly the uses the check flags,
  and links each definition on the first notes site, in the order given, whose published `anchor-index.json` holds it;
  `check-local-macros/` bundles the same three pieces for flagging macros defined outside `Morrison-Lab/macros`;
  `check-fform-paren/` (Python, stdlib only, gha#1082) flags `\name\paren{...}` (or `\sb{`, `\cb{`) on a line a PR adds when the macros file defines `\namef`,
  and suggests `\namef{...}`.
  It takes its diff model from `check-common/diffscope.py` (gha#1856): added lines only, moved lines exempt, skip-not-fall-back, warn-only by default.
  It takes its Markdown masking from `check-common/mdmask.py` (gha#1856), so keep `check-common` beside it.
  The known f forms are read from `macros-file` (`latex-macros/macros.qmd` by default), and a missing file skips with a warning, because without it no f form is known;
  `check-write-idiom/` (Python, stdlib only, gha#1121, from psw#297) flags a line a PR adds in a `.qmd` or `.md` file that opens, after an optional list marker and label such as `(a)`, with `Write` followed by `the`, `a` or `an`,
  because "Write ..." hides whether to derive, express, state or give.
  It takes its diff model and Markdown masking from `check-common` (added lines only, moved lines exempt, skip-not-fall-back, fails by default), and its env vars use the `CWI_` prefix.
- `check-iterate-subscripts/` (Python, stdlib only, lds#2435) flags a gradient-descent iterate written with a subscript (`\vcoef_t`, `\vcoef_{t+1}`) on a line a PR adds, and suggests `\iterpoint{\vcoef}{t+1}` (psw#543).
  It takes the same diff model as `check-fform-paren` (added lines only, moved lines exempt, skip-not-fall-back), and takes its git, diff, and file helpers from `check-common/diffscope.py` and its Markdown masking from `check-common/mdmask.py`, so keep `check-common` beside it.
  It blocks by default (`fail: true`), because the rule is deterministic once the `symbols` (default `vcoef steplen`) and `indices` (default `t \iter`) are named.
  A number index (`\vcoef_0`, often a true parameter) and a letter not in `indices` (`k`, often a coordinate) pass, so a caller adds `k` only where a page uses it for an iteration.
  Its env vars use the `CIS_` prefix.
- `check-ball-neighborhoods/` (Python, stdlib only, gha#2156, from psw#684) flags math on a line a PR adds that writes a neighborhood as a norm inequality (`\norm{\vx - \vx^*} < \delta`, `\abs{x - c} < \delta`, `|x - a| < \delta`), and suggests membership in a ball, `\vx \in \ball{\vx^*}{\delta}`.
  It anchors on each `<`, `\lt`, `\le`, `\leq`, or `\leqslant`, then looks left for a norm or absolute value (`\norm{}`, `\abs{}`, `\|`, `|`, `\lVert`, `\lvert`, with `\left`, `\right`, sizing, and a subscript) whose content holds a top-level binary minus.
  A bare `|` pairs with the nearest `|` before it at the same group depth, so a conditioning bar earlier in the span does not mislead it.
  A right-hand side holding another norm (the triangle inequality, a Lipschitz bound), a difference whose first operand is a number (a step-size condition `\abs{1 - \steplen} < 1`), a norm with no difference, and a difference of two symbols bounded by a plain number (`\abs{\prob_i - \outvar_i} < 1`, gha#2202) pass.
  Measured 2026-11-20 over lds, mds, pds, sds, mcs, and psw: 49 hits, of which 45 are neighborhoods.
  Two of the rest are the ball's own definition, so it blocks by default (`fail: true`).
  The allow comment needs a reason: `<!-- check-ball-neighborhoods: allow: <reason> -->`.
  It takes the same diff model as `check-iterate-subscripts` and its math spans from `check-common/mdmask.py`, so keep `check-common` beside it.
  Its env vars use the `CBN_` prefix.
- `check-index-parens/` (Python, stdlib only, gha#2224, from Ezra's question of 2026-11-29 on Morrison-Lab/lds#3405) flags an observation index written in parentheses in math on a line a PR adds: a parenthesized subscript (`y_{(i)}`), a data symbol applied to an index (`y(i)`, `\hat{y}(i)`), and an f form applied to one (`\modmemf{i}`), and suggests a plain subscript, `y_i`.
  The applied rule checks only the data symbols in `symbols` (outcome, predictor, prediction, and error letters and macros), because `f(i)`, `p(j)`, and `\pi(i)` are functions of an integer.
  The f-form rule reads the one-argument macros of `macros-file` whose body parenthesizes `#1`, so `\coef{j}` (a subscript) passes,
  and `functions` (default `\foldof`) exempts a function of an integer.
  The default `indices` are `i j \iobs`: `k` and `n` are left out because `p_{(k)}` and `x_{(n)}` are order statistics.
  Parenthesized superscripts (`\hat{f}^{(-i)}`, `x^{(t)}`) pass.
  Measured 2026-11-29 with `whole-tree: true`: 561 hits in lds (every one the observation convention it replaces), 18 in sds (every one an order statistic or a jackknife deletion), 1 in psw (the ❌ counterexample of the rule), and none in mds, pds, mcs, or psc.
  So it blocks by default (`fail: true`).
  The allow comment needs a reason: `<!-- check-index-parens: allow: <reason> -->`.
  It takes the same diff model as `check-ball-neighborhoods` and its math spans from `check-common/mdmask.py`, so keep `check-common` beside it.
  Its env vars use the `CIP_` prefix.
- `check-number-sets/` (Python, stdlib only, from Ezra's approval of 2026-12-01 in the lds project) flags the natural numbers in math on a line a PR adds (`\mathbb{N}`, `\Bbb N`, `\mathbbm{N}`, `\mathds{N}`, `\Nat`, `\bbN`, `\N`, `\naturals`, with any script, so `\mathbb{N}_0` and `\mathbb{N}^*` too), the integers with a `+` script (`\mathbb{Z}^+`, `\bbZ_{+}`, `\mathbb{Z}^n_+`), and the double-struck N character anywhere outside code, and suggests `\nonnegints` or `\posints` from Morrison-Lab/macros, since sources disagree about whether those sets include 0.
  It also flags a spelled-out lower bound of 0 or 1 (`\mathbb{Z}_{\geq 0}`, `\bbZ_{>0}`), what the macros print.
  `check-macro-expansions` catches it too since gha#2263, but only warns by default.
  A line that defines a macro (`\def`, `\newcommand`, `\providecommand`) passes.
  Measured 2026-12-01 with `whole-tree: true`: 33 hits in mcs, 13 in macros (its notation comparison), 12 in mds, 4 in pds, 3 in psw, 2 in lds, 1 in sds, and none in rme.
  So it blocks by default (`fail: true`).
  The allow comment needs a reason: `<!-- check-number-sets: allow: <reason> -->`.
  It takes the same diff model as `check-index-parens` and its math spans from `check-common/mdmask.py`, so keep `check-common` beside it.
  Its env vars use the `CNS_` prefix.
- `check-raw-operatorname/` (Python, stdlib only, from Ezra's request of 2026-12-21 in the CSCI 201 project, after a review comment on Morrison-Lab/dsc#82 asked for a `\len` macro) flags a raw `\operatorname` or `\operatorname*` call in math on a line a PR adds, and asks for a named macro from Morrison-Lab/macros instead (`\len`, `\lenf{x}`), since notes repositories never define a macro locally.
  A longer command (`\operatornamewithlimits`), `\mathrm{...}`, a macro definition line, code, comments, and front matter pass.
  Measured 2026-12-21 with `whole-tree: true`: 56 hits in mcs, 293 in dsc, 7 in csci201, and none in ifp or acc.
  The hits are many and each needs a library macro first, so they convert when edited.
  It takes the same diff model as `check-number-sets` and blocks by default (`fail: true`).
  The allow comment needs a reason: `<!-- check-raw-operatorname: allow: <reason> -->`.
  It takes its math spans from `check-common/mdmask.py`, so keep `check-common` beside it.
  Its env vars use the `CRO_` prefix.
- `check-coef-subscripts/` (Python, stdlib only, gha#2322, from Ezra's request of 2026-12-03 in the Data 571 project) flags a numbered coefficient of a covariate named with a letter, such as `\hcoef{1} w`, in math on a line a PR adds, and asks for `\hcoef{w} w`.
  The intercept, an indexed covariate, a power, a function's value, and a lone generic `x` pass.
  It takes its diff model and Markdown reading from `check-write-idiom` and its math spans from `check-common/mdmask.py`, so keep both beside it.
  It reads each masked line itself, because the engine skips an allowed line, which can hold the `$$` that opens a display equation.
  It warns by default, since the notes repositories have not been measured; its env vars use the `CNC_` prefix.
  The allow comment needs a reason, and before a display equation it covers the whole equation: `<!-- check-coef-subscripts: allow: <reason> -->`.
- `check-cross-site-links/` (Python, stdlib only, gha#2758, from Ezra's question of 2026-12-23 in the CSCI 481 project) flags a link to a label on another lab site that uses the full address, on a line a PR adds, and suggests the short form `[text](@site:id)` that qwx's `cross-site-xrefs.lua` reads.
  It is quiet where the page's Quarto project does not load the filter, where the other site publishes no `anchor-index.json`, and where the index does not hold the label.
  A label on another page than the address names counts only when it has a Quarto prefix and sits on one page, since two pages can share an id.
  Measured 2026-12-23 with `whole-tree: true` over 14 sites: 10,888 hits in ten of them (6,223 in lds), of which 2,330 name a page the label has since left.
  It loads `check-write-idiom`'s engine like `check-title-references`, with `judges_links` set, so a line whose only change is to a link counts as new.
  Keep `check-write-idiom` and `check-common` beside it.
  It is warn-only by default (`fail: false`) while pull requests try it out.
  The allow comment needs a reason: `<!-- check-cross-site-links: allow: <reason> -->`.
  Its reference page holds the writer and reviewer instructions.
  Its env vars use the `CCSL_` prefix.
- `check-bare-mid/` (Python, stdlib only, from Ezra's question of 2026-12-02 on Morrison-Lab/pds#555 and the sweep in Morrison-Lab/pds#556) flags a bare `\mid` in math on a line a PR adds, and suggests `\condE`, `\condVar`, `\condCov`, `\condPr`, `\condpmf`, `\condpdf`, `\condcdf`, `\given`, or `\setbuild` from Morrison-Lab/macros.
  A longer command (`\midpoint`), a macro definition line, code, comments, and front matter pass.
  It takes the same diff model as `check-number-sets` and blocks by default (`fail: true`).
  A macro-only edit that rewrites an old line counts as an added line, so the other diff-scoped checks judge it again: sweep in batches under the file cap.
  The allow comment needs a reason: `<!-- check-bare-mid: allow: <reason> -->`.
  It takes its math spans from `check-common/mdmask.py`, so keep `check-common` beside it.
  Its env vars use the `CBM_` prefix.
- `check-recall-links/` (Python, stdlib only, gha#2451, from Ezra's pick of 2026-12-14 in the lds project) fails a recall div (`::: {.recall}`) that links to no definition: no `@def-x`, no `@site:def-x`, and no Markdown link whose target holds `#def-`.
  A recall div restates, in a page's own notation, a definition made on another page or site, so the link to the original is what makes it a recall rather than an unsourced definition.
  A link anywhere inside the div counts, nested divs included, but not one in code or an HTML comment.
  A recall div is reported when a PR adds any line from its opening to its closing fence, moved lines are exempt, and a missing base skips rather than falling back.
  It blocks by default (`fail: true`).
  The allow comment needs a reason: `<!-- check-recall-links: allow: <reason> -->`.
  It may sit inside the div or on the line before the opening fence.
  Its reference page holds the writer and reviewer instructions.
  It takes its git helpers from `check-common/diffscope.py` and its masking from `check-common/mdmask.py`, so keep `check-common` beside it.
  Its env vars use the `CRL_` prefix.
- `check-undefined-notation/` (Python, stdlib only, from Ezra's question of 2026-12-11 in the lds project ("how did the checks and reviews miss this?") about `\Pr(X \in dx)` in Morrison-Lab/pds's definition of expectation) flags a use of a notation form in math on a line a PR adds when no file the globs match introduces the form.
  The forms are regular expressions: the bundled `forms.csv` holds `differential-event` and `measure-differential`, and a caller's `forms-file` can add more.
  The list is a ratchet: a form a review finds used without a definition joins it, with a test for the use and one for a near miss.
  A line introduces a form when the form sits left of a defining relation (`\eqdef`, `\coloneqq`, `\defeq`, `\triangleq`, `:=`) in the same math span, when it is inside a `.notation` div or a file matching `notation-files`, or when its prose says it gives notation ("denotes").
  "We write" does not count, since psw#671 names notation with "denote".
  A `$$` display counts as introduced when the prose line just before it ends with a colon and says it gives notation ("is denoted by:"), as Morrison-Lab/pds#608 writes it.
  A form on the right of `\eqdef` is used, not introduced, which is how the pds case passed every review.
  Introductions are read from the whole tree, and uses only from added lines.
  The exception is a diff that removes the last introduction of a form, or of a semantic macro that opens a definition (`\Nat \eqdef ...`) or a math span in a notation div or page: every remaining use is then reported, added or not (Morrison-Lab/mcs#448, gha#2569).
  Only the base versions of the files the diff touches are read for this, since every other file is the same at both ends, and TeX's own commands (`TEX_COMMANDS`) are never tracked.
  The head is read with a looser rule (a "denotes" sentence, every macro in a notation div), so a rewording can only hide a removal; an update step such as `\vx \eqdef \vx - g` introduces nothing.
  Measured 2026-12-11 with `whole-tree: true`: 5 uses in pds (the motivating ones) and none in lds, mds, sds, mcs, rme, or psw, so it blocks by default (`fail: true`).
  A mode that treats every semantic macro as a form found 50 macros with no introduction in pds.
  Most of them are defined on mcs or mds, so that mode waits until the check can read sibling sites.
  It takes the same diff model as `check-bare-mid`, and its math spans from `check-common/mdmask.py`, so keep `check-common` beside it.
  The allow comment needs a reason: `<!-- check-undefined-notation: allow: <reason> -->`.
  Its reference page holds the writer and reviewer instructions.
  Its env vars use the `CUN_` prefix.
- `check-mixed-macro-forms/` (Python, stdlib only, from Ezra's pick of "Build it now" on 2026-12-03 in the lds project) flags a div or passage whose math writes one quantity in two forms, such as the average fit as both `\avgfitf` and `\Epredvalf`.
  It reads the forms from `forms-file`, Morrison-Lab/macros' `data/equivalent-forms.csv` by default, one row per form with the macros that write it, so its workflow checks out the macros submodule as `check-fform-paren`'s does.
  A unit is a top-level fenced div, or the lines between one heading or div fence and the next.
  A line, or a whole display equation, that uses both forms states the identity and passes, so a derivation step that applies the definition between the forms is not reported.
  Measured 2026-12-03 with `whole-tree: true` over lds: no hits once display equations count as one statement (two before, both such steps).
  It reports a unit only when a line a PR adds uses one of its forms, takes the moved-line exemption from `check-common/diffscope.py` and its math spans from `check-common/mdmask.py`, and blocks by default (`fail: true`).
  A missing forms file skips with a warning.
  The allow comment needs a reason: `<!-- check-mixed-macro-forms: allow: <reason> -->`.
  Its env vars use the `CMMF_` prefix.
- `check-prose-symbols/` (Python, stdlib only, from Ezra's "psw:" rule of 2026-12-02, Morrison-Lab/psw#748) flags a quantity noun named in prose with no symbol in a definition or result div (`prefixes`, default `def thm lem prp cor`), on a line a PR adds, as in lds's "the variance of the prediction of the fitted model at `$x$`".
  A noun is paired by math after it, after a copula, or before it, by an `of` phrase that ends in a symbol, or by a symbol in apposition after an argument.
  Math after a preposition ("at `$x$`") names the argument and pairs nothing.
  A noun after "that" or "this" refers back and is never reported, and each unpaired noun is reported once per div.
  Div titles, blockquotes, code, comments, and front matter are skipped.
  Measured 2026-12-03 with `whole-tree: true` over lds: 150 findings, mostly real, so it is warn-only by default (`fail: false`).
  It takes the same diff model as `check-bare-mid`, and its math spans from `check-common/mdmask.py`, so keep `check-common` beside it.
  The allow comment needs a reason: `<!-- check-prose-symbols: allow: <reason> -->`.
  Its env vars use the `CPSY_` prefix.
- `check-precedence-parens/` (Python, stdlib only, Ezra's rule of 2026-11-19) flags math on a line a PR adds that leaves a logical connective's precedence implicit:
  a relation (`\in`, `=`, `<`, `\equiv`, ...) unparenthesized in an operand of `\land`, `\lor`, `\Rightarrow`, or `\Leftrightarrow` (`x \in A \lor x \in B`),
  and two kinds of connective at one level, or a repeated implication (`P \land Q \lor R`).
  It parses each math span into groups (parentheses, brackets, braces, and macro arguments), then judges each group alone, so `(x \in A) \lor (x \in B)` passes;
  separators (`,`, `:`, `&`, `\\`, `\text`, quantifiers, `\eqdef`) end an operand.
  The single arrows `\to`, `\rightarrow`, and `\leftrightarrow` are not connectives, because the notes use them for functions, limits, and digraph paths.
  It takes the same diff model as `check-iterate-subscripts` (added lines only, moved lines exempt, and skip-not-fall-back), and it blocks by default (`fail: true`).
  It takes its math spans from `check-common/mdmask.py`'s `math_spans`, moved there from `check-macro-expansions`, so keep `check-common` beside it.
  Its env vars use the `CPP_` prefix.
- `check-double-inequalities/` (Python, stdlib only, psw's "Avoiding double inequalities", from Ezra's question on Morrison-Lab/pds#492) flags a double inequality in math on a line a PR adds, such as `a < x < b` or `0 \le p \le 1`, where interval membership says it once.
  A clause is exactly three operands joined by two order relations pointing the same way.
  A longer chain, or one mixing in `=`, is an ordering or a derivation and passes.
  It loads `check-precedence-parens`' tokenizer and parser by path, so a group (`\Pr{a < X \le b}`) is a clause of its own, and separators and connectives end one.
  Keep `check-precedence-parens` and `check-common` beside it.
  Measured 2026-11-24 with `whole-tree: true`: 66 hits in pds and 6 in psw, the psw ones on the pages that state the rule.
  It takes the same diff model as `check-precedence-parens` and blocks by default (`fail: true`).
  The allow comment needs a reason: `<!-- check-double-inequalities: allow: <reason> -->`.
  Its env vars use the `CDI_` prefix.
- `check-prose-math-relations/` (Python, stdlib only, psw's "Make the prose say what the formula says", from Ezra's question of 2026-12-02 about Morrison-Lab/lds's `thm-bayes-rule-classifier`) flags the sentence that runs into a `$$` display when its last clause names a relation ("proportional to", "approximately", "at most", "less than", "equals") whose symbols neither the display nor the sentence's inline math shows.
  A result div's title gets the same test against the div's math.
  The passes are its judgment, and each has a test.
  They cover a display with no relation symbol, a negated phrase, a counting phrase, a phrase that inline math completes, a bold term, and a difference ("by which").
  Macros whose body is one relation symbol (`\dsim`, `\eqdef`) are read from `macros-file`, so its workflow checks out the macros submodule as `check-fform-paren`'s does.
  Measured 2026-12-02 with `whole-tree: true` over 5,150 displays: 3 hits in lds, all real, and none in mds, pds, or sds.
  It is warn-only by default (`fail: false`) until more pull requests have run it.
  It takes the same diff model as `check-double-inequalities`, except that a finding is in scope when a PR adds any line of its sentence or display.
  The allow comment needs a reason: `<!-- check-prose-math-relations: allow: <reason> -->`.
  Its env vars use the `CPMR_` prefix.
- `check-tautological-equations/` (Python, stdlib only, Ezra's question of 2026-11-19 on Morrison-Lab/mds#835) fails when the two sides of an equality render identically once the shared macros are expanded, such as `\bform{\matr{A}}{\vx}{\vy} \eqdef \tp{\vx} \matr{A} \vy`.
  It expands every macro the macros file defines (`\providecommand`, `\newcommand`, `\renewcommand`, `\def` with parameters, and `\DeclareMathOperator`, multi-line bodies included), splits each equation only at a top-level relation (not inside braces, parentheses, or brackets in any mix, `\left...\right`, or a non-alignment environment), and compares neighbouring sides after dropping spacing, sizing, `\tag`, `\label`, single-token groups, and trailing punctuation.
  An argument-free macro that expands to a relation (`\eqdef`) is a split point, and in an alignment a row opening with a relation continues the previous row's chain.
  It takes the same diff model as `check-macro-expansions`, but an equation is reported when a PR adds any of its lines, and it blocks by default (`fail: true`).
  Measured 2026-11-19 over lds, mds, pds, sds, mcs, and psw: 13 hits in about 57,000 equations, four of them notation tautologies and the rest deliberate reflexivity statements that take `<!-- check-tautological-equations: allow -->`.
  Its env vars use the `TE_` prefix.
- `check-double-transposes/` (Python, stdlib only, Ezra's question of 2026-12-09 about the design-matrix definition in Morrison-Lab/lds) fails on a transpose applied to something that already ends in a transpose, such as `\tp{\vdesign\pt{\vx_1}}`, where `\pt{x}` already prints `(x)^\top`, or `\tp{\tp{x}}`, `x^\top^\top`, and `x^{\top\top}`.
  It loads `check-tautological-equations` by path for its tokenizer, macros-file parser, expander, and equation splitter, so keep that directory and `check-common` beside it.
  It expands only the macros whose expansion prints a transpose mark, so its message quotes readable source, and enters a trailing group only when nothing visible closes it.
  It enters the argument of a one-argument macro whose body ends in that argument (`\matr`).
  It does not enter `\paren` or `\frac`, so `\tp{\paren{\tp{x}}}` passes.
  Measured 2026-12-09 with `whole-tree: true`: 3 hits in lds (the one definition), none in mds, pds, sds, mcs, rme, psw, pdv, or macros.
  It takes the same diff model as `check-tautological-equations` and blocks by default (`fail: true`).
  The allow comment needs a reason: `<!-- check-double-transposes: allow: <reason> -->`.
  Its reference page holds the writer and reviewer instructions.
  Its env vars use the `CDT_` prefix.
- `check-citation-authors/` (Python, stdlib only, gha#2144, from psw#679) flags an author's surname typed next to a citation of the same source,
  such as `James et al. [@james2021islr, Figure 6.7]`, where `@james2021islr [Figure 6.7]` already prints the names.
  A capitalized word within six words before a citation key is flagged when the key starts with that word in lower case,
  so the match leans on the lab's bib keys starting with the first author's surname.
  The window reaches back onto the previous line of the paragraph and stops at the previous sentence end;
  link text and emphasis are blanked first, since a name there is part of a term or title (`[Cook's distance](#def-x)`, `**Cox proportional hazards**`).
  An author-suppressed `[-@key]`, a crossref, and an email pass.
  It loads `check-write-idiom`'s engine like `check-avoided-words`, so keep `check-write-idiom` and `check-common` beside it.
  It is warn-only by default (`fail: false`), as the issue asks, while the false-positive rate is measured.
  Measured 2026-11-20 over psw, rme, and lds (whole tree): 2, 2, and 190 hits.
  The ones read by hand were nearly all true, mostly video lists in lds (`Starmer explains [x](url) [@starmer2018x]`);
  the false ones were a standard's name (`ISO 80000-2:2019 [@iso80000_2_2019]`) and an eponym outside emphasis (`the Elman recurrent layer [@elman1990time]`).
  A name that is part of what a method, a result, or a work is called now passes (gha#2166): it is a possessive or follows an article, and one of the next four words is a noun in `NAMED_THINGS`, or a capitalized one in `TITLED_WORKS`.
  Measured again 2026-12-22: 139 hits in lds, 15 in pds, 7 in ifp, 6 in sds, and 5 in the other twelve notes repositories, with no such name among those read.
  The allow comment needs a reason: `<!-- check-citation-authors: allow: <reason> -->`.
  Its env vars use the `CCA_` prefix.
- `check-swallowed-citations/` (Python, stdlib only, from Morrison-Lab/lds#3239) flags an in-text crossref (`@eq-x`, `@fig-x`, and the other Quarto prefixes) followed, with only spaces or one line break between them, by a bracket holding a citation, such as `@eq-x [@key, section 3]`.
  Pandoc reads the bracket as the crossref's suffix, so the pair parses as one `Cite` and the cited source drops out of the page with no warning (checked with `quarto pandoc -t native`, Quarto 1.10).
  Punctuation, a blank line, a link, a crossref inside a bracket, and an ordinary citation followed by a bracket pass.
  A finding sits on the bracket's line and is in scope when that line or the crossref's line is added, so the scanner sets `wants_scope`.
  It loads `check-write-idiom`'s engine like `check-citation-authors`, so keep `check-write-idiom` and `check-common` beside it.
  It blocks by default (`fail: true`), because the defect is silent in the render.
  Measured 2026-11-28 with `whole-tree: true`: 6 hits in lds, 1 each in mds, pds, and mcs, none in sds, psw, or psc, all dropped citations.
  The allow comment needs a reason: `<!-- check-swallowed-citations: allow: <reason> -->`.
  Its env vars use the `CSC_` prefix.
- `check-citation-locators/` (Python, stdlib only, from Morrison-Lab/lds#3923) flags a citation locator, not in braces, that holds "and" or "&", such as `[@key, Sections 1.1 and 4.1]`.
  Pandoc ends a locator at the first word, so a numeric style prints `[4, Sec. 1.1] and 4.1`, with the tail outside the citation and its link (checked with Quarto's Pandoc 3.10, `numeric-author.csl`, and `numeric-citations.lua`).
  A braced locator, "and" in a prefix or between citations, a link, and a span pass.
  A bracket that spans a line break is not matched.
  It loads `check-write-idiom`'s engine like `check-swallowed-citations`, so keep `check-write-idiom` and `check-common` beside it.
  It blocks by default (`fail: true`), because the stray text shows only in the render.
  Measured 2026-12-12 with `whole-tree: true`: 8 hits in lds, none in gha.
  With `whole-locator` (off by default, gha#2683) it flags any other unbraced locator Pandoc does not read whole: an unknown label (`Appendix B`, `equation 4`), or text after the numbers (`Section 3.4, equation 3.41`).
  `WHOLE_RE` lists what Pandoc does read, so extend it when Pandoc reads a form it lacks, and check the form with `quarto pandoc --citeproc` first.
  It is off by default because an author-date style prints the same text inside the parentheses.
  Measured 2026-12-22 with both `true`: 402 hits among 1,093 locators in ten notes repositories, each one printed outside its citation by Pandoc.
  With `web-parts` (off by default, gha#2476) it warns, whatever `fail` says, about an external link with no fragment in a sentence that names a section of that page, and about a link whose only fragment is `#:~:text=`.
  It is off by default because no course repository was measured, and `annotation-gate` turns a warning into a failure.
  `PART_RE` lists the wordings that name a part.
  The allow comment needs a reason: `<!-- check-citation-locators: allow: <reason> -->`.
  Its env vars use the `CCL_` prefix.
- `check-chunk-options/` (Python, stdlib only, gha#2498, moved from Morrison-Lab/lds, lds#2956) flags an option line (`#|`, or the engine's own comment mark, such as `//|` in `{ojs}` and `--|` in `{sql}`) below the unbroken option block at the top of an executable chunk, which knitr and Quarto read as a comment, so the option is dropped with no warning.
  A chunk is reported when a PR adds any line from its opening fence to the option, since a comment added over an old option is what drops it, so the scanner sets `wants_scope`.
  In a `{racket}` chunk only a `#| key:` line counts, since `#| ... |#` is a Racket block comment.
  It loads `check-write-idiom`'s engine like `check-citation-locators`, so keep `check-write-idiom` and `check-common` beside it.
  It blocks by default (`fail: true`), because the defect is silent in the render.
  Measured 2026-12-22 with `whole-tree: true`: no hits in ten notes repositories.
  The allow comment needs a reason: `# check-chunk-options: allow: <reason>`.
  Its reference page holds the writer and reviewer instructions.
  Its env vars use the `CCO_` prefix.
- `check-ojs-blocks/` (Python, stdlib only, gha#2591, from Morrison-Lab/lds#2467) flags an unnamed block cell (`{ ... }` at the top level of an `{ojs}` chunk) that never returns or yields a value itself, since Quarto then prints `undefined` on the page.
  A `return` inside a nested function does not count, and neither does a bare `return`.
  A named cell and a chunk with `output`, `include`, or `eval` false pass.
  It reads the code with a small JavaScript tokenizer (strings, templates, regexes, and comments).
  Compared 2026-12-22 with `@observablehq/parser` 4.5 on 134 real chunks and about 3,500 generated ones: no difference.
  It loads `check-write-idiom`'s engine like `check-chunk-options`, with `wants_scope` set, so keep `check-write-idiom` and `check-common` beside it.
  It blocks by default (`fail: true`).
  The allow comment needs a reason: `// check-ojs-blocks: allow: <reason>`.
  Its reference page holds the writer and reviewer instructions.
  Its env vars use the `COJ_` prefix.
- `check-list-markers/` (Python, stdlib only, gha#2499, moved from Morrison-Lab/lds, lds#370) flags a wrapped line of a list item that opens with a lettered or roman marker (`(C)`, `b.`, `iv)`), which Pandoc's `fancy_lists` reads as the start of a new list and renumbers.
  lds writes no lettered lists and flagged every such line.
  Here a deliberate list passes.
  A line is flagged when it follows text in the same run of lines, no earlier line of the run opens with a marker, the run is part of a list item, and either the marker is not `a`, `A`, `i`, or `I` or the line before it stops mid-sentence.
  Pandoc reads a marker in an ordinary paragraph as text (checked with `quarto pandoc -t native`).
  It reads `.qmd` files only by default, since GitHub's Markdown has no lettered lists.
  Measured 2026-12-22 with `whole-tree: true`: no hits in 13 notes repositories, csci201's 64 lettered choices among the lines it passes.
  It loads `check-write-idiom`'s engine like `check-citation-locators`, so keep `check-write-idiom` and `check-common` beside it.
  It blocks by default (`fail: true`), because the defect shows only in the render.
  The allow comment needs a reason: `<!-- check-list-markers: allow: <reason> -->`.
  Its reference page holds the writer and reviewer instructions.
  Its env vars use the `CLM_` prefix.
- `check-example-placement/` (Python, stdlib only, gha#2500, partly moved from Morrison-Lab/lds, lds#279) keeps definitions, results, and examples together with four rules.
  `missing-example` flags a definition or result div with no `#exm-` or `#exr-` after it.
  `misplaced-example` flags an example after a run of definitions that links only to an earlier one (lds#3972).
  `orphan-example` flags an example whose definition or result moved away (gha#2411).
  `stray-example` flags a new example with no link whose section has no definition or result before it, or an exercise after the last one (gha#2153).
  It warns even with `fail: true`, because what an example illustrates needs judgment.
  A run of adjacent definitions shares the example after the run.
  Between a div and its example it skips supporting content, such as a proof, a remark, a figure, a callout, or a comment.
  It reads the pages at HEAD and at the merge base.
  It reports a finding when the base has none with the same rule and id.
  It works this way because removing an include strands an example that no diff line touches.
  It expands includes with `build-dependency-graph`'s `expand_traced` and reads the merge base with `check-common/basetree.py`, so keep both directories beside it.
  An orphan is an example whose nearest definition or result at the base, under the same heading, no longer comes before it, unless the change links a new one, the lost one's link still resolves, or a new id took its place.
  So a whole-tree run, which has no base, reports none.
  Measured 2026-12-22 with `whole-tree: true`: no missing example in lds, 23 to 169 in each of acc, dsc, lads, mcs, mds, pds, rme, and sds, and 6 misplaced examples over all sites, so it is warn-only by default (`fail: false`).
  The allow comment needs a reason: `<!-- check-example-placement: allow: <reason> -->`.
  Its reference page holds the writer and reviewer instructions.
  Its env vars use the `CEP_` prefix.
- `check-table-captions/` (Python, stdlib only, gha#1948) flags a pipe table, a grid table, or a chunk that calls a table-printing function when it has no `#tbl-` label and caption.
  A captioned `#tbl-` or `#fig-` div around the table, a `: Caption {#tbl-x}` line beside it, or a chunk's `tbl-` label with a `tbl-cap` satisfies it.
  It reads one file at a time, so a subfile's table inside a div of the page that includes it takes the allow comment.
  It takes its diff model from `check-write-idiom`'s engine (with `wants_scope`, since a table is reported when any of its lines is added) and its float parsing from `check-self-contained-captions`, so keep both directories, `check-one-div-per-subfile`, and `check-common` beside it.
  Measured 2026-12-22 with `whole-tree: true`: 250 tables in 12 of 18 notes repositories, and the ones read by hand had no caption, so it blocks by default (`fail: true`).
  The allow comment needs a reason: `<!-- check-table-captions: allow: <reason> -->`.
  Its reference page holds the writer and reviewer instructions.
  Its env vars use the `CTC_` prefix.
- `check-nested-python-calls/` (Python, stdlib only, gha#2434, from Ezra's nested-call rule of 2026-10-09 and Morrison-Lab/lds#3952) flags a call passed straight to another call, `f(g(x))`, in the `{python}` chunks of `.qmd` files, which `lms`'s `nested_call_linter()` does for R and Ruff does not do.
  It parses each chunk with `ast`, so a chunk Python cannot parse is not read.
  A method chain passes, and so does the argument of `print()` or `display()`, since R shows a value without a call around it.
  plotnine's `aes()` and polars' `pl.col()` pass as `aes()` does in R.
  A constructor counts, as `c(...)` does in the R rule.
  A call nested through an operator is not seen, as in `lms`.
  It loads `check-write-idiom`'s engine like `check-citation-locators`, with `wants_scope` set, so keep `check-write-idiom` and `check-common` beside it.
  Measured 2026-12-22 with `whole-tree: true`: 1,427 hits in lds, 36 in sds, 20 in rme, 10 in mds, 4 in pds, and none in mcs or psw.
  It reads only added lines, so it blocks by default (`fail: true`).
  The allow comment needs a reason: `# check-nested-python-calls: allow: <reason>`.
  Its reference page holds the writer and reviewer instructions.
  Its env vars use the `CNP_` prefix.
- `check-legend-position/` (Python, stdlib only, gha#2342, from Ezra's legend rule of 2026-12-07 on pdv's "Placing Legends" page) flags a legend placed beside or above its plot.
  In ggplot2 that is a `legend.position` of `"right"`, `"left"`, or `"top"`, and in Observable Plot it is `legend: true`.
  In matplotlib it is a `loc` of `"outside ..."` that is not `"outside lower ..."`, and a `legend()` call whose `bbox_to_anchor` has an x of at least 1.
  In plotly it is a vertical legend, and a legend whose x is over 1.
  An inset legend passes, since the check cannot see whether it covers data.
  `implicit: true` (off by default) also flags a ggplot2 or plotly chunk that draws a legend and gives it no place.
  A theme set for the whole project is not read, so lds and sds leave the input off.
  It reads code chunks in a page, and an `.R` or `.py` file in full, so its scanner sets `wants_path` as well as `wants_scope`.
  It loads `check-write-idiom`'s engine like `check-citation-locators`, so keep `check-write-idiom` and `check-common` beside it.
  Measured 2026-12-22 with `whole-tree: true`: 26 hits in lds, 6 in mcs, 2 in sds, 2 in rme, 1 in pds, and none in the other six notes repositories, all true, so it blocks by default (`fail: true`).
  The allow comment needs a reason: `check-legend-position: allow: <reason>`.
  Its reference page holds the writer and reviewer instructions.
  Its env vars use the `CLP_` prefix.
- `check-simulated-data/` (Python, stdlib only, gha#2025, from psw's "Prefer real data" rule of 2026-11-15) flags a `#exm-` or `#exr-` div, with the solution after it, whose chunks build a data frame from random draws.
  A draw alone, a draw inside a loop, a function, or `replicate()`, a div that reads a dataset, and a div about simulation or resampling pass.
  It loads `check-write-idiom`'s engine, `check-legend-position`'s chunk reader, and `check-one-div-per-subfile`'s div patterns, so keep those directories and `check-common` beside it.
  It warns by default and does nothing in `content-checks`, because no notes repository has been measured.
  The allow comment needs a reason: `<!-- check-simulated-data: allow: <reason> -->`.
  Its env vars use the `CSD_` prefix.
- `check-page-figures/` (Python, stdlib only, gha#2477, from Ezra's "we should be trying harder to add figures" of 2026-12-15 and psw's "Show each idea applied and in a figure") flags a page that holds at least `min-divs` (default 3) `#def-` and `#exm-` divs and no figure.
  A page is a file whose name does not start with `_`, read with its includes expanded through `build-dependency-graph`'s `expand_traced`, so keep that directory and `check-common` beside it.
  An image, a `#fig-` div, a chunk with a `fig-` label, a chunk with a caption or alt text, and a `{mermaid}` or `{dot}` chunk each count, and a reference to a figure elsewhere does not.
  A page is in scope when a PR adds a line to it or to a file it includes.
  Measured 2026-12-22 with `whole-tree: true`: 61 pages in 9 of 12 notes repositories, 24 of them in psw and 11 in mcs, many of them about writing or notation, so it is warn-only by default (`fail: false`).
  The allow comment needs a reason: `<!-- check-page-figures: allow: <reason> -->`.
  Its reference page holds the writer and reviewer instructions.
  Its env vars use the `CPF_` prefix.
- `check-citation-placement/` (Python, stdlib only, gha#2346 part 1, from Ezra's question of 2026-12-15 on Morrison-Lab/lads#16, "why is the citation in the middle of the phrase") flags a bracketed citation that follows a bold or italic term inside a div whose id prefix is in `prefixes` (default `def`) while the sentence goes on after it, such as `A **unit vector** [@key] is a vector ...`.
  The citation then splits the defined phrase, where psw's "place a citation right after the claim it supports" puts it at the end of the sentence or clause.
  Up to eight words may sit between the term and the citation (`an **operation** on $S$ with $k$ inputs [@key] is ...`), across line breaks within a paragraph, but not a copula such as "is", which starts the claim the citation may close.
  A citation followed by `.`, `:`, `;`, `!`, `?`, `)`, `]`, or the end of the paragraph passes, and so does a cross-reference such as `[@def-x]`.
  It reads paragraphs with math, code spans, comments, fences, display math, headings, and front matter masked, and an id-less div takes the kind of the div around it.
  The gap words must be separated by whitespace and end before whitespace or a bracket, which keeps the match linear: the first draft let a word split two ways and hung on a long paragraph.
  Measured 2026-12-15 with `whole-tree: true`: 96 hits in mcs, 85 in lads, 61 in mds, 13 in pds, 11 in lds, 4 in ifp, 2 in ids, and none in sds or gha.
  A sample of 34 read by hand was all the shape the rule forbids, so it blocks by default (`fail: true`).
  A finding is in scope when a PR adds the citation's line or the term's line, moved lines are exempt, and a missing base skips rather than falling back.
  The allow comment needs a reason, on the citation's line or the line before: `<!-- check-citation-placement: allow: <reason> -->`.
  Its reference page holds the writer and reviewer instructions.
  It takes its git helpers from `check-common/diffscope.py` and its masking from `check-common/mdmask.py`, so keep `check-common` beside it.
  Its env vars use the `CCP_` prefix.
- `check-template-identity/` (Python, stdlib only, gha#2154, for qwt#207) fails a repository made from a template
  while the files it names still hold the template's repository URL, Pages URL, or a literal listed in `strings`.
  The template ships the caller, so each new repository runs it.
  Where `repository` equals `template`, it passes with a notice.
  It is whole-tree like `check-search-shortcut`, because a value nobody changed is on no line a diff adds,
  and it exits 2 when no tracked file matches `files`, whatever `fail` says.
  A match that is part of a longer name on either side (`<name>-fork`, `my-<owner>.github.io`) does not count,
  and `check-template-identity: allow: <reason>` on a line keeps a credit link.
  It takes its file listing and flag reader from `check-common/diffscope.py`, so keep `check-common` beside it.
  Its env vars use the `CTI_` prefix.
- `check-generated-files/` (Python, stdlib only, Morrison-Lab/ai-config#6610) runs a caller's generator command and fails when the run changed, deleted, or created a file under `paths`,
  so a committed generated file cannot drift from the data file it is written from.
  It is whole-tree, because a stale file is on no line a diff adds.
  It exits 2, whatever `fail` says, when no command is given, when the tree already differs from `HEAD` before the run (a changed tracked file, or a new file `.gitignore` does not cover), or when the generator exits non-zero.
  `fail` is fail-closed: only an explicit `false` makes it advisory.
  It takes its file listing from `check-common/diffscope.py`, so keep `check-common` beside it.
  Its env vars use the `CGF_` prefix.
- `check-lone-subfloats/` (Python, stdlib only, gha#2173) flags a figure (`#fig-`) or table (`#tbl-`) float whose reader sees one subfigure or subtable, when a PR adds a line to it (Ezra, 2026-11-20).
  Its subfloats are the same-kind floats directly inside it: a nested float div, a `fig-`/`tbl-` labeled chunk, or a `{#fig-}` image or `{#tbl-}` table caption.
  A chunk with `include`, `output`, or `eval` false is none.
  It flags a float with one subfloat, a float whose subfloats sit one per tab of a tabset (a figure div wrapping a language tabset whose chunks keep their `fig-` labels, so each tab shows a lone "(a)" or "(b)"), and a chunk with a one-entry `fig-subcap` or `tbl-subcap`.
  A tab is a heading at the level of the tabset's first heading.
  A subfloat outside the tabset counts in every tab's view.
  Measured 2026-11-20 over lds: 138 hits, all one per tab, the same 138 a scan of the published HTML finds.
  It takes the same diff model as `check-exm-figures` (moved lines exempt, skip-not-fall-back), blocks by default (`fail: true`), and takes its div and fence parsing from `check-one-div-per-subfile` and its git helpers from `check-common/diffscope.py`, so keep the three directories together.
  The allow comment needs a reason: `<!-- check-lone-subfloats: allow: <reason> -->`.
  Its env vars use the `CLS_` prefix.
- `check-stub-sections/` (Python, stdlib only, gha#2423, from Ezra's question of 2026-12-11 about the stub sections left on Morrison-Lab/lds's linear regression page) flags a heading whose short body says only, sentence by sentence, that its content moved to or is on another page.
  A section runs to the next heading of any level, outside fences, comments, and divs; a body with a fence, div, list, table, image, or include, or more than eight text lines, is not a stub.
  Measured 2026-12-11 with `whole-tree: true`: 11 hits in lds, and none in psw or mds.
  It takes the diff model of `check-lone-subfloats` (a section is reported when a PR adds any of its lines, moved lines are exempt, and a missing base skips rather than falling back) and blocks by default (`fail: true`).
  It takes its fence, div, and comment parsing from `check-one-div-per-subfile` and its git helpers from `check-common/diffscope.py`, so keep the three directories together.
  The allow comment needs a reason: `<!-- check-stub-sections: allow: <reason> -->`.
  Its reference page holds the writer and reviewer instructions.
  Its env vars use the `CSS_` prefix.
- `check-duplicate-definitions/` (Python, stdlib only, gha#1994, from the Morrison-Lab/lds#3846 audit) flags a `#def-`, `#thm-`, `#lem-`, `#cor-`, or `#prp-` div a PR adds a line to when its id, or a name of the same kind (title term, alias, or a definition's bold term), already exists in another file of the repository or on a lab site named in `sites` (an error) or `warn-sites` (a warning).
  Sites are read from their published qwt `anchor-index.json`, whose v2 `xrefs` carry titles; an unreadable index is a warning, never a silent pass.
  A name holding math is not compared, and names are compared after dropping links, punctuation, and a plural `s`.
  Measured 2026-12-09 with `whole-tree: true` over lds with `sites: 'mcs mds pds sds'`: 104 findings, about 55 of them id matches with sds; the name matches read by hand mixed real duplicates (`def-training-set` and `def-training-data`) with homonyms such as "kernel" and "label".
  It takes the same diff model as `check-tree-lists`, with moved lines exempt and no fallback to the whole tree, and it blocks by default (`fail: true`).
  It takes its div and fence parsing from `check-one-div-per-subfile` and its git helpers from `check-common/diffscope.py`, so keep the three directories together.
  The escape comment needs a reason: `<!-- local-definition-ok: <how this one differs> -->`.
  Its env vars use the `CDD_` prefix.
- `check-bitmap-figures/` (Python, stdlib only, Morrison-Lab/lds#3086) flags a new bitmap figure where a script-generated vector graph would do (Ezra, 2026-11-21): a bitmap file the diff adds, an added image reference to one, and an added raster figure device (`fig-format: png`, `dev: png`, or a `ggsave()` or `savefig()` call that writes a bitmap).
  Images, `<img>` tags, fences, and HTML comments count only in a markup file (`.qmd`, `.Rmd`, `.md`, `.html`).
  A script or YAML file is read as code, for `include_graphics()` and the devices.
  `paths-ignore` allows a screenshot directory, both its files and references that resolve into it.
  It takes the diff model of `check-exm-figures` (moved lines exempt, skip-not-fall-back), finds added files with `git diff --diff-filter=A -M` so a rename is not new, and blocks by default (`fail: true`).
  It takes its fence and comment parsing from `check-one-div-per-subfile`, and its git helpers and code-span masking from `check-common`, so keep the three directories together.
  The allow comment needs a reason, on the flagged line or the line above: `<!-- check-bitmap-figures: allow: <reason> -->`.
  Its env vars use the `CBF_` prefix.
- `check-equation-labels/` (Python, stdlib only, moved from Morrison-Lab/ids#201) flags a `$$ ... $$` display equation with no `{#eq-...}` label on the line of its closing `$$`, when a PR adds a line to it, because the `equation-anchors` filter gives a permalink only to a labeled equation.
  It skips `$$` in fences, code spans, and HTML comments, and a backslash escapes a `$`; a `$$` that opens no equation ends at the next blank line, as Pandoc ends display math there.
  It takes the diff model of `check-lone-subfloats`: an equation is reported when a PR adds any of its lines, moved lines are exempt, and with no base it skips rather than falling back.
  It blocks by default (`fail: true`).
  A fully labeled repository (ids) calls it with `whole-tree: true`.
  It takes its git helpers from `check-common/diffscope.py` and its masking from `check-common/mdmask.py`, so keep `check-common` beside it.
  The allow comment needs a reason, on the opening line or the line before: `<!-- check-equation-labels: allow: <reason> -->`.
  Its env vars use the `CEL_` prefix.
- `check-figure-alt-text/` (Python, stdlib only, gha#2510, from the 2026-12-17 course-development gap review, WCAG 2.1 SC 1.1.1) flags a Markdown image with empty alt text and no `fig-alt` attribute, an `<img>` with no `alt` (`alt=""` passes as decorative), and an executable chunk whose label starts with `fig-` or that sets `fig-cap` with no `fig-alt`.
  It reads chunk options from `#|`, `%%|`, and `//|` lines and from the chunk header, in either spelling (`fig-alt`, `fig.alt`), and skips non-executable fences, code spans, and HTML comments.
  A finding is reported when a PR adds any of its lines (for a chunk, any line from fence to fence), moved lines are exempt, and with no base it skips rather than falling back.
  Measured 2026-12-17 with `whole-tree: true`: 20 hits in csci201 (Mermaid diagrams), 1 in dsc, none in mcs, ifp, dsa, afl, mcsg, or gha, all true.
  A `fig-alt` written as a YAML list or block scalar (indented `#|` lines under the key), an `{...}` attribute block, and an `<img>` tag can each span lines, and each counts.
  The first measurement (29 in dsc, 6 in mcs) was taken before that and read no hit; all 6 in mcs and 28 in dsc were such multi-line alt text.
  It blocks by default (`fail: true`), and it checks presence, not quality, so its reference page tells reviewers to read the alt text.
  It takes its git helpers from `check-common/diffscope.py` and its masking from `check-common/mdmask.py`, so keep `check-common` beside it.
  The allow comment needs a reason, on the flagged line or the line before (a chunk's opening fence): `<!-- check-figure-alt-text: allow: <reason> -->`.
  Its env vars use the `CFA_` prefix.
- `check-figure-keys/` (Python, stdlib only, gha#2568, from the week diagrams on Morrison-Lab/csci201's calendar, psw#864) flags a Mermaid flowchart whose visual styles carry meaning but whose caption never says what each one means.
  It reads `{mermaid}` chunks and the `.mmd` files their `file:` option names, and finds four encodings: dotted links beside solid ones, thick links beside thin ones, node colors that differ, and bold nodes beside plain ones.
  An encoding counts only when the diagram uses two or more of its styles, so one style used throughout needs no key; invisible links, text links, and arrows inside labels are not styles.
  A key counts when a word for the style ("dashed", "thick", "shaded", a color name, "bold") appears in the `fig-cap`, in the caption of an enclosing `#fig-` div, or in up to three lines of text before the fence, not across an earlier fence.
  Measured 2026-12-21 with `whole-tree: true`: 18 findings in csci201 and none in mcs, dsc, or ifp, which hold no Mermaid diagram.
  Of the 18, 13 are the week diagrams (dashed links in 8, fills in 5, under a caption that keys only bold), 1 is an unkeyed thick border on the course-chain diagram, and 4 are dashed links whose key sits in a list more than three lines above the section.
  Those 4 are why it is warn-only by default (`fail: false`): whether a key placed further away is close enough is the writer's judgment.
  It takes the diff model of `check-equation-labels`: a diagram is reported when a PR adds any of its lines, moved lines are exempt, and a missing base skips rather than falling back.
  The allow comment needs a reason, on the line before the fence or before the `#fig-` div: `<!-- check-figure-keys: allow: <reason> -->`.
  Its reference page holds the writer and reviewer instructions.
  It takes its git helpers from `check-common/diffscope.py` and its masking from `check-common/mdmask.py`, so keep `check-common` beside it.
  Its env vars use the `CFK_` prefix.
- `check-forward-crossrefs/` (Python with PyYAML, gha#2453, from Ezra's questions of 2026-12-14 about moving content between Morrison-Lab/lds pages) reads each page that `_quarto-website.yml`'s sidebar lists, in order, with includes expanded, and flags a use of content the reader has not reached yet.
  The three kinds are an exercise, example, solution, definition, or result div citing a label defined further down its page, outside that div; an `@id` citation of, or link to, a label first defined on a later page; and a plain mention of a term (two or more words by default) whose definition div is later.
  With `later-sites` set, a link to a site later in the course sequence is a fourth kind, outside reading boxes, video boxes, and sections headed as further reading (gha#2561).
  It loads `check-term-links` by path for its masking and term matching, and `build-dependency-graph` by path for `sidebar_pages` and `expand_traced`, which keeps each expanded line's source line and the include lines that brought it in, so keep those directories and `check-common` beside it.
  It reads the site at HEAD and at the merge base (the base tree read by `check-common/basetree.py` with `git ls-tree` and `git cat-file`, since `git archive` drops `export-ignore` paths, with each submodule linked to the checkout's copy, so a submodule bump is not seen) and reports the HEAD findings the base lacks, matched by kind, use-line text, and label or term rather than by line number or path.
  So a moved or deleted line or include, a term renamed inside its definition, and a sidebar reorder are reported when they create a forward reference the base lacked, and renaming a file alone is not.
  With no base a diff-scoped run skips rather than falling back.
  The bundle runs it (gha#2473); there a repository with no sidebar gets a log line, not a warning.
  Its script clones `prior-repos` itself, through `check-common/priorsites.py`.
  Measured 2026-12-14 with `whole-tree: true`: 822 findings in lds, 117 in mds, 43 in pds, 159 in sds, and 17 in psw, many of them deliberate previews, so it is warn-only by default (`fail: false`).
  The allow comment needs a reason, on the use's line: `<!-- check-forward-crossrefs: allow: <reason> -->`.
  Its reference page holds the writer and reviewer instructions.
  Its env vars use the `CFX_` prefix.
- `check-submodule-includes/` (Python, stdlib only, gha#2404) flags an `include` shortcode on a line a PR adds whose path resolves into a git submodule other than those in `allow-submodules` (default `latex-macros`), because the lab's notes sites link to each other's content with `@mcs:` references rather than include another site's `_subfiles/`.
  It reads the submodule paths from `.gitmodules`, so no submodule needs to be checked out.
  A path is resolved from the root when it starts with `/`, and otherwise from the including file's directory and each directory above it, since a nested include resolves against the top-level page.
  A path that escapes the repository resolves nowhere.
  A shortcode in a fence or an HTML comment still counts, since Quarto expands it there.
  An escaped shortcode does not count.
  Measured 2026-12-11 with `whole-tree: true`: no hits in mcs, ifp, dsc, afl, dsa, csci201, or qwt at their current `main`.
  The trees of ifp and dsc from before ifp#29 and dsc#18 had 10 hits each.
  It takes the diff model of `check-equation-labels`, where moved lines are exempt and a missing base skips rather than falling back.
  It blocks by default (`fail: true`).
  It takes its git and file helpers from `check-common/diffscope.py`, so keep `check-common` beside it.
  The allow comment needs a reason, on the shortcode's line or the line before: `<!-- check-submodule-includes: allow: <reason> -->`.
  With `orphans: true` (`orphan_subfiles.py`), it also warns about a `_subfiles` file that no page includes when the PR edits it or removes its include.
  Its env vars use the `CSI_` prefix.
- `check-orphaned-submodules/` (Python, stdlib only, gha#2671) fails when the index holds a submodule (mode 160000) whose path has no entry with a `url` in `.gitmodules`.
  It reads the index, both for the submodules and for `.gitmodules`, so it needs no submodule checked out.
  It is whole-tree like `check-junk-files`, since an old orphan stops a checkout as much as a new one.
  It takes its annotation escaping from `check-common/diffscope.py`, so keep `check-common` beside it.
  Its env vars use the `ORPHSUB_` prefix.
- `check-csv-width/` (Python, stdlib only, gha#1801, from a five-field row under a four-column header in Morrison-Lab/lds#2220) flags a CSV row whose field count differs from the header's.
  It reads each CSV file a PR changes in full, not only the added lines, because an edit to the header changes what every row should hold.
  A CSV file cannot hold a comment, so `paths-ignore` is the only exemption.
  It reads only names ending in `.csv`, whatever `globs` says, because `content-checks` can pass one shared `globs` to every check.
  It takes its git helpers from `check-common/diffscope.py`, so keep `check-common` beside it.
  Its reference page holds the writer and reviewer instructions.
  Its env vars use the `CSVW_` prefix.
- `check-sources-record/` (Python, stdlib only, gha#2509) fails a PR that adds a new page (a file matching `pages`, default `chapters/*.qmd`, whose base name does not start with `_`) when the sources record (`sources-file`, default `data/sources.csv`) has no row whose `;`-separated `covers` field names it.
  The record is the open-materials survey that Morrison-Lab/ai-config's `shared/workflow/survey-open-materials.md` asks for before new course content (ai-config#6891).
  It also validates the record: the ten-column header, the field count, and the `kind` and `outcome` values, which a `none found` row may leave empty.
  In diff mode it reads the record only when the PR adds a page or edits the record, so a malformed record does not block unrelated work.
  A renamed page is not new, and a missing base skips rather than falling back.
  A file that another file matching `pages` includes is a partial, not a page (gha#2519).
  A page split off from existing pages is not new either (gha#2531): more than half of its lines of text must have left existing pages in the same diff.
  Code, comments, div fences, and lines of fewer than four words do not count, each removed line counts once, and text a changed or renamed page still holds is not moved.
  The text of a subfile the diff adds counts as the page's own, and a page with fewer than five counted lines is never a split.
  Measured on lds 2026-12-19: the new pages of the open page splits took 0.70 to 0.96 of their text from existing pages, and none of the 86 pages with five or more counted lines shared more than 0.38 with another.
  An `adapt-public` row whose `license` holds an `NC` or `SA` token needs that license text in each page it covers or a file the page includes (Ezra's per-item-notice decision of 2026-12-17, ai-config#6892); in diff mode a row is checked only when the PR changes the record, a covered page, or one of its includes.
  Measured 2026-12-17 with `whole-tree: true`, before any record existed: every page reported in mcs (27), ifp (41), csci201 (27), dsc (22), dsa (10), and afl (6), so a caller seeds `data/sources.csv` first.
  It blocks by default (`fail: true`).
  The allow comment needs a reason, anywhere in the page: `<!-- check-sources-record: allow: <reason> -->`.
  Its reference page holds the writer and reviewer instructions.
  It takes its git and file helpers from `check-common/diffscope.py`, so keep `check-common` beside it.
  Its env vars use the `CSR_` prefix.
- `check-answer-space/` (Python, stdlib plus poppler, gha#2266) fails an exam whose rendered student PDF leaves too little room after a question: less than `min-space`, or less than `ratio` times that question's answer length in the key PDF.
  It is whole-render, its env vars use the `CAS_` prefix, and the selftest sets `CAS_REQUIRE_POPPLER` so a runner without poppler fails rather than skips.
- `check-derivations/` (Python with SymPy, PyYAML, and NumPy, moved from Morrison-Lab/lds, lds#3523) checks each step of a displayed derivation that a `<subfile>.derivations.yml` sidecar names: it must follow from the line before by the rules its justification names, and every line must be true under the simulated model of `simulate_derivations.py`.
  It is whole-tree, not diff-scoped, because a sidecar names its displays and a change to a rule in `derivations/` can break a step no diff touches.
  The bundled notation and rules are in `derivations/`, and a caller merges its own over them with `notation`.
  The action pins the three packages and installs them in a virtual environment under `$RUNNER_TEMP`, since a self-hosted runner's `python3` may refuse a system-wide `pip install`.
  Its tests copy a real lds proof and pin each defect class the lds reviews found, so keep them when changing the parser or the normalizations.
  A path named in `paths` with no sidecar, or a missing `notation` file, exits 2 whatever `fail` says.
  A step that needs a `definition: true` rule must cite it as "definition of X", link one of its anchors, and write its glyphs (lds#3581);
  a sidecar's `definition-exempt` list holds older steps, and an old checker ignores that key, so a caller adds the list before the tag slides.
  Its env vars use the `CDV_` prefix.
- `check-r-head/` (Python, stdlib only, gha#2122) flags an R statement that prints a dataset through `head()` in a data div:
  every `{r}` chunk of a file whose base name matches `data-files` (default `_dat-*`), and every `{r}` chunk inside a `#dat-` div.
  Ezra's rule (2026-11-19) is "just not to print data in data divs": `head()` anywhere else, or with its result assigned or used, is fine, <!-- check-avoided-words: allow -->
  because `df-print` decides how much of a printed data frame each format shows.
  It splits each chunk into top-level statements (brackets and braces open a statement, a trailing operator continues it, `;` splits it),
  and flags one whose last pipeline stage is `head`, or `print()` of it, unless the statement assigns.
  A statement is reported when a PR adds any of its lines.
  It takes the same diff model as `check-iterate-subscripts` (moved lines exempt, skip-not-fall-back), and it blocks by default (`fail: true`).
  It takes its git, diff, and file helpers from `check-common/diffscope.py` and its fence pattern and comment masking from `check-common/mdmask.py`, so keep `check-common` beside it.
  Its env vars use the `CRH_` prefix.
- `check-language-suffix-names/` (Python, stdlib only, from Morrison-Lab/lds#3152) flags a name ending in a language suffix (`_py`, `_r`, `_jl` by default) that a line a PR adds binds in a `{python}`, `{r}`, or `{julia}` chunk, or in an `.R`, `.py`, or `.jl` script a glob names.
  Ezra's rule (Morrison-Lab/lds#3146) is that a Python object takes the same name as its R counterpart, since each language keeps its own namespace.
  A binding is an assignment target, R's right assignment, a loop variable, a definition, a Python `as` target, or a walrus target;
  a use, an assignment to an element, an assignment to an attribute, a keyword argument, and a name in a string or a comment pass.
  A binding of a name the file already bound at the merge base passes too, so a new right-hand side for an existing name needs no allow comment, which students would see in the rendered code (Morrison-Lab/lds#3634).
  Only R names hold a dot, so `obj.x_py = 1` elsewhere is an attribute.
  It takes the same diff model as `check-r-head` (moved lines exempt, skip-not-fall-back, `whole-tree` on request), and it blocks by default (`fail: true`).
  The allow comment needs a reason: `# check-language-suffix-names: allow: <reason>`.
  It takes its git, diff, and file helpers from `check-common/diffscope.py` and its fence pattern and comment masking from `check-common/mdmask.py`, so keep `check-common` beside it.
  Its env vars use the `CLN_` prefix.
- `check-avoided-words/` (Python, stdlib only, psw#418) flags words a style source advises against on a line a PR adds in a `.qmd` or `.md` file:
  `above` or `below` used for a place in the document, `just`, `easy` and `easily`, time-relative words such as `currently` and `recently`, and a generic placeholder set such as `domain A`.
  The sources are the Google developer documentation style guide's word list and "Timeless documentation" page.
  It loads `check-write-idiom`'s engine (`scan_markdown`, `run_check` and `main` take a scanner, env prefix and wording) instead of copying it, so the diff model and Markdown masking (added lines only, moved lines exempt, skip-not-fall-back, warn-only by default) live in one place, and its env vars use the `CAW_` prefix.
  Its `paragraphs` input (`off` by default, `warn`, or `fail`; gha#2269) also reads the unchanged lines of a paragraph or list item the diff edits.
  The engine does this (`edited_paragraphs`), so another check that loads it only has to declare the input and set its `<PREFIX>PARAGRAPHS`,
  unless its scanner sets `wants_scope`.
  It stays off by default because the annotation gate fails on a warning too.
  Keep the three directories together: `check-avoided-words/check-avoided-words.py` finds the engine at `../check-write-idiom/check-write-idiom.py`, which takes its git and diff helpers from `../check-common/diffscope.py` (gha#1856).
- `condor-batch/` holds `condor-batch.sh`, which `.github/actions/condor-batch` runs to send a job's steps to the WWU CS clusters as one HTCondor job,
  and `image/`, the Apptainer recipes those jobs run in.
  A repository that needs its own render image uses `image/repo-ci.def` through `image/build-repo-ci.sh <repo>`,
  and declares what differs in its own `.github/ci-image/` (`apt-packages.txt`, `tlmgr-packages.txt`, and the required `test.sh`),
  rather than gaining a recipe here (gha#2064).
  `.github/actions/student-copy-render` runs a grading repository's student-copy check as one such job, with its lines from `student-copy-render/`.
- `content-checks/` (Python, gha#1848) is not a check either: it runs every bundled content check from one caller,
  so merging a check here is all of its wiring.
  It bundles a check whose `action.yml` has the uniform shape: a `base-ref` input, at most a setup-python step, a step that installs the bundle's own `requirements.txt` (exactly the command in `INSTALL`), and one `python3` step on a script beside it, and env values that are all `${{ inputs.X }}`.
  A check that needs another site's files clones them in its own script (`check-common/priorsites.py`), not in its workflow, or the bundle cannot give them (gha#2473).
  Each check runs with `CONTENT_CHECKS_BUNDLE=true`, so one that needs what many callers lack, such as a sidebar, can skip there with a log line instead of a warning.
  A check of another shape is not bundled and keeps its own caller.
  A bundled check with an `exempt` input (`check-pr-concerns`, `check-pr-size`) is lifted by its label (`mixed-ok`, `size-exempt`), the labels the standalone workflows use (gha#2456).
  The reusable workflow passes the labels from the event payload as `pr-labels`, a JSON array (`toJSON`), so a label name holding a comma or a bracket stays whole and cannot lift a check by one of its parts; it needs no `pull-requests` permission, because widening permissions breaks callers.
  The input takes only that JSON form (empty or `null` is no labels), so no label name is ambiguous, and `exempt-labels:` rejects any value that is not a non-empty string.
  The payload freezes the labels, so a reopen or a push refreshes them.
  The example caller also runs on `labeled` and `unlabeled`, so adding or removing a label runs the checks again; a re-run replays the old payload (gha#2524).
  `EXEMPT_LABELS` in the script holds the defaults and `exempt-labels:` in the caller's config renames one, for a check that declares an `exempt` input only.
  It runs each check through `run-check/run-check.sh`, and the checks load `check-common/`, so keep both beside it.
  `run-caller-checks.py` beside it is the pre-push form (gha#2120, gha#2566): in a consumer's checkout it runs the bundle and each standalone caller of a bundled check that the consumer's own workflows call.
  It passes each caller's `with:` values, merges the base in a temporary worktree as CI's merge ref does, and lists the calls it cannot run, so a check that joins the bundle needs nothing there.
- `check-common/` (Python, stdlib only, gha#1856) is not a check: it holds `diffscope.py`, the one copy of the diff-scoping helpers.
  Those are the git calls, the `-U0` diff parser, and the rename and ignore handling.
  `anchor_index.py` beside it fetches a lab site's published `anchor-index.json`,
  for `check-duplicate-definitions`, `check-title-references`, and `check-cross-site-links`.
  `includes.py` beside it resolves the path an `include` shortcode names, trying each directory above the including file,
  for `check-geometric-figures`, `check-function-graphs`, and `check-contour-3d`.
  `basetree.py` beside it writes the tree at the merge base into a directory,
  for a check that reads whole pages at both ends (`check-forward-crossrefs`, `check-example-placement`).
  `spelling.py` beside it holds the British spelling list and its American forms (gha#2095):
  `check-avoided-words` flags the list, and `parse_diff` adds each deleted line's American respellings to the deleted set,
  so a line whose only change is a spelling fix reads as moved in every check that uses the moved-line test.
  The deleted set is a `DeletedTexts`, whose `in` also passes a line whose only change is to its inline links (gha#2133).
  A page split repoints `old.qmd#id` links across many lines of old prose,
  and without this every diff-scoped check judged that prose as new (Morrison-Lab/mds#839: 14 findings, 13 of them old prose).
  Fix such a moved-line gap here, once, rather than with per-line exemption markers in the consumer.
  `diffscope.new_lines` gives a check of what a line says its added lines, moved ones left out,
  and `diffscope.placed_lines` gives a check of where a line stands (a heading's level, the order of two divs) the moved ones too, without those whose links or spelling alone changed (gha#2469).
  `diffscope.added_blocks` is for a line too plain to identify itself, such as "Yes." or a chunk option: its `moved` asks that the lines around it moved too.
  `check-common/tests/test_moved_lines.py` runs these checks over a moved, a relinked, and a new sample.
  Add a new diff-scoped check to its `SAYS` or `STANDS` table.
  `check-definition-equations` and the four checks that load it (`check-definition-expectation`, `check-results-in-remarks`, `check-result-definition-links`, `check-corollary-sources`) judge a line moved into another div,
  and pass over a faulty div that moved whole, through `diffscope.CarriedOver`.
  It counts each faulty block's text in the changed files at the merge base and now, so a copy, a trimmed block, and a block that was not faulty before are still reported.
  Prefer it to `AddedLines.moved` in a new check of whole blocks: git keeps some lines of a moved block as context, and `moved` then reads the block as new.
  An annotation's `file=` value goes through `diffscope.escape_property`, or `escapeProperty` of `annotations.mjs` beside it in JavaScript,
  because a comma or a colon in a file name otherwise breaks the annotation (gha#1931).
  `check-common/tests/test_annotations.py` fails a script that writes the name unescaped.
  `prbody.py` beside it reads the pull request's current body with the job token the reusable workflows pass as `PR_BODY_TOKEN` (gha#2462);
  a check that reads the body calls `prbody.current_body`, because the event's copy is frozen on a re-run.
  `mdmask.py` beside it holds the Markdown masking (code spans, HTML comments, and the fence pattern) that `check-write-idiom`, `check-fform-paren`, `check-macro-expansions`, and `check-local-macros` share.
  Each of those keeps its own fence state.
  Its code-span pattern, `CODE_SPAN_RE`, closes a span only on a backtick run of the same length.
  A check that masks code spans uses it rather than a pattern of its own;
  `grep -rln 'mdmask' --include=*.py .` lists the checks that do.
  `check-term-links` masks comments and code spans with `mask_markdown_line`.
  `PARAGRAPH_CODE_SPAN_RE` is the same pattern over one paragraph or body, where a span may cross a line break;
  `check-extracted-lemmas` and `check-exercise-question-paragraph` use it.
  `replace_comments` removes or replaces each closed HTML comment, and with `bang=True` closes one on `--!>` too.
  It scans with `find`, because CodeQL flags a `<!--.*?-->` regex as bad HTML filtering.
  A check that strips comments uses it rather than a pattern of its own.
  A check puts the directory on `sys.path` and imports it.
  A composite action runs from a checkout of the whole repository, so `../check-common` is always beside it.
  Fix a diff-scoping bug there, and in any copy a check still carries until it moves onto the module.
  List files with `diffscope.git_paths`, which adds `-z` to a listing command such as `ls-files`.
  Without it git quotes a name holding `"`, a backslash, or a tab even under `core.quotepath=false`, and only `-z` avoids it (gha#1923).
  `git status --porcelain` also quotes a name holding a space (git 2.43.0, gha#1930), so decode every status path with `diffscope.unquote_git_path`.
  `check-one-div-per-subfile` re-exports the helpers under their old underscore names for the checks that load it, until each moves onto the module directly.
  Before removing a helper from a check, find the checks that load its script (`grep -rl '<name>.py' --include=*.py .`, because a loader may build the path from `Path` segments) and keep each name they call as an alias, since only their tests notice the removal (gha#1947).
  `check-write-idiom` keeps `parse_diff`, `compile_globs`, and `GIT_DIFF_ARGS` as names for the checks that load it as their engine, and takes the code behind them from the module.
- `check-code-messages/` (Python, stdlib only) keeps R's printed diagnostics out of rendered code.
  It lints calls known to print a message, and it scans a rendered site for stderr output blocks.
  It takes its git calls and diff parser from `check-common/diffscope.py` (gha#1856), so keep `check-common` beside it.
  It passes over a call that moved together with the run of non-blank code lines around it, since `geom_smooth() +` reads the same in every plot.
- `check-bare-yes-no/` (Python, stdlib only) takes its git calls and diff parser from `check-common/diffscope.py` (gha#1856), so keep `check-common` beside it.
- `check-code-fold/` (Python, stdlib only) takes its git calls and diff parser from `check-common/diffscope.py` (gha#1856), so keep `check-common` beside it.
- `check-base-r-tabs/` (Python, stdlib only) takes its git calls and diff parser from `check-common/diffscope.py` (gha#1856), so keep `check-common` beside it.
  It also warns, whatever `fail` says, about a tabset in which two languages draw random numbers and at least one uses its own generator (`random-numbers`, off by default until a repository is measured, gha#2026, rule Morrison-Lab/psw#646).
  `DRAW_RES` lists the calls that draw, per language, and in diff mode one of them must be on an added line.
  The opt-out is `<!-- synced-rng: none: reason -->`.
- `check-def-title-synonyms/` (Python, stdlib only) takes its git calls and diff parser from `check-common/diffscope.py` (gha#1856), so keep `check-common` beside it.
- `check-def-wiktionary/` (Python, stdlib only) takes its git calls and diff parser from `check-common/diffscope.py` (gha#1856), so keep `check-common` beside it.
  Its Wikipedia query follows redirects, so a lookup answers with the target's title for a redirect, and `same_topic` decides whether to flag it (gha#2389).
- `check-def-commentary/` (Python, stdlib only) takes its git, diff, and file helpers from `check-common/diffscope.py` (gha#1856), so keep `check-common` beside it.
- `check-definite-antecedents/` (Python, stdlib only) takes its git, diff, and file helpers from `check-common/diffscope.py` and its code-span pattern from `check-common/mdmask.py` (gha#1856), so keep `check-common` beside it.
- `check-definition-equations/` (Python, stdlib only) takes its git, diff, and file helpers from `check-common/diffscope.py` (gha#1856) and its diff arguments from `check-write-idiom`'s engine, so keep both directories beside it.
  Its `prose-only` rule (gha#2346) warns about a definition with no display equation, and never blocks unless a caller sets `prose-only: fail`.
  It re-exports `_run_git`, `_read_lines`, `_split_list`, and `_env_flag` for `check-definition-expectation`, `check-results-in-remarks`, and `check-result-definition-links`, which load it as their base, until each moves onto the module directly.
- `check-div-ids/` (Python, stdlib only) takes its git, diff, and file helpers from `check-common/diffscope.py` (gha#1856), so keep `check-common` beside it.
- `check-exercise-background/` (Python, stdlib only) takes its git calls and diff parser from `check-common/diffscope.py` (gha#1856), so keep `check-common` beside it.
- `check-exercise-before-result/` (Python, stdlib only) takes its git, diff, and path-ignore helpers from `check-common/diffscope.py` (gha#1856), so keep `check-common` beside it.
- `check-exercise-question-paragraph/` (Python, stdlib only) takes its git calls and diff parser from `check-common/diffscope.py` (gha#1856), so keep `check-common` beside it.
  It keeps `_flag` as a name for `diffscope.env_flag`, because `check-exercise-ends-with-task` loads it and calls `_flag` and `wanted_lines`.
- `check-extracted-lemmas/` (Python, stdlib only) takes its git, diff, file, and path-ignore helpers from `check-common/diffscope.py` (gha#1856), so keep `check-common` beside it.
- `check-heading-siblings/` (Python, stdlib only) takes its git, diff, and path-ignore helpers from `check-common/diffscope.py` (gha#1856), so keep `check-common` beside it.
- `check-hybrid-sentences/` (Python, stdlib only) takes its git, diff, file, and path-ignore helpers from `check-common/diffscope.py` (gha#1856), so keep `check-common` beside it.
- `check-joined-clauses/` (Python, stdlib only, Ezra's question of 2026-12-11 about a sentence on Morrison-Lab/csci201's home page) flags a prose sentence or list item that joins two statements with a semicolon outside brackets, with `min-words` (default 3) words on each side, since separate facts belong in separate sentences or a bullet list.
  It masks code, math, comments (multi-line ones too), front matter, headings, tables, link targets, attribute blocks, shortcodes, URLs, entities, and quotations.
  It takes the paragraph model of `check-hybrid-sentences` with list items split out, moved lines exempt, and skip-not-fall-back.
  Measured 2026-12-11 with `whole-tree: true`: 57 hits in csci201, 46 in mcs, 24 in ifp, 13 in dsc, and 4 in ccds, nearly all two independent clauses.
  Whether they are separate facts is the writer's judgment, so it is warn-only by default (`fail: false`), and its reference page holds the writer and reviewer instructions.
  The allow comment needs a reason: `<!-- joined-ok: <reason> -->`.
  It takes its git, diff, and file helpers from `check-common/diffscope.py` and its masking from `check-common/mdmask.py`, so keep `check-common` beside it.
  Its env vars use the `CJC_` prefix.
- `check-back-references/` (Python, stdlib only, gha#2586, from psw#617) flags a sentence that says the notes already did something ("we showed earlier", "these notes have already fit", "the previous exercises", "as before") and holds no link, citation, or cross-reference.
  "Already" and "earlier" alone are not flagged, since nearly all of their uses in lds say nothing about the notes.
  It loads `check-joined-clauses` for its paragraphs, masking, and `run_check`, which takes a `check` function for this, so keep that directory and `check-common` beside it.
  Measured 2026-12-22 with `whole-tree: true`: 13 hits in lds, 6 in rme, 3 in psw, and none in mds, pds, mcs, or dsc.
  8 of the 13 in lds were real, so it is warn-only by default (`fail: false`).
  It sees that a link is missing, not that the linked place did the work, and its reference page gives the reviewer that half.
  The allow comment needs a reason, in the paragraph: `<!-- back-reference-ok: <reason> -->`.
  Its env vars use the `CBKR_` prefix.
- `check-inline-examples/` (Python, stdlib only, Ezra's question of 2026-12-11 about a "For example" paragraph at the end of a remark on Morrison-Lab/dsc's Relations page) flags an example marker ("for example", "for instance", "as an example", "e.g.") on a line a PR adds inside a div whose id prefix is in `prefixes` (default `def thm lem cor prp cnj rem`), since an example belongs in its own `#exm-` div.
  A div with no id takes the kind of the div around it, and a nested `#exm-`, `#exr-`, or `#fig-` div is not read.
  It reads divs and fences as `check-def-commentary` does, with moved lines exempt and skip-not-fall-back.
  Measured 2026-12-11 with `whole-tree: true`: 16 hits in mcs, 4 in dsc, 1 in ifp, 1 in ccds, and none in csci201, all examples inside a definition or remark.
  Whether a short aside deserves its own div is the writer's judgment, so it is warn-only by default (`fail: false`), and its reference page holds the writer and reviewer instructions.
  The allow comment needs a reason, on the line or the line before: `<!-- check-inline-examples: allow: <reason> -->`.
  It takes its git, diff, and file helpers from `check-common/diffscope.py` and its comment and code-span masking from `check-common/mdmask.py`, so keep `check-common` beside it.
  Its env vars use the `CIE_` prefix.
- `check-equation-runs/` (Python, stdlib only, Ezra's question of 2026-12-17 about a solution on Morrison-Lab/csci201's prerequisite self-test) flags a sentence on a line a PR adds that lists `min-equations` (default 3) or more inline equations one after another, joined only by commas, semicolons, "and", or "or", since psw's "One equals sign per line" puts them in a display, one equation on each row.
  An equation is an inline math span holding `=` or a code span holding ` = `; `==`, `<=`, `>=`, `!=`, and `:=` are not, and equations with other words between them are an argument, not a run.
  It skips fences, display math, comments, front matter, headings, and tables, reads list items as separate sentences, exempts moved lines, and skips rather than falling back when there is no base.
  Measured 2026-12-17 with `whole-tree: true`: 45 hits in mcsg, 15 in mcs, 9 in csci201, 7 in dsc, and 1 each in ifp and psw.
  It found none in afl or dsa.
  It reads only added lines, so it blocks by default (`fail: true`), and a run that reads well in a sentence takes an allow comment; its reference page holds the writer and reviewer instructions.
  The allow comment needs a reason, on one of the sentence's lines or the line before its paragraph: `<!-- check-equation-runs: allow: <reason> -->`.
  It takes its git, diff, and file helpers from `check-common/diffscope.py` and its masking from `check-common/mdmask.py`, so keep `check-common` beside it.
  Its env vars use the `CER_` prefix.
- `check-hardcoded-values/` (Python, stdlib only, gha#2334) flags a number typed into the prose of a page whose code could compute it, on a line a PR adds, since such a number belongs in the prose as inline code.
  Rule `typed-result` reports a decimal with `min-significant-digits` (default 3) or more significant digits outside math, on a page that runs code: the file or a file in its include tree holds an `{r}`, `{python}`, or `{julia}` chunk.
  Rule `assigned-literal` reports a number equal to a literal the code assigns at the start of a statement, read from the chunks of the file, of the files it includes and of the files that include it, the files those chunks `source()`, and `#| file:` files.
  A sibling's code is not read, and a value with one significant digit or an integer below `min-integer` (default 10) is not compared: the first design read both and gave 492 findings in lds, most of them coincidences.
  Measured 2026-12-21 with `whole-tree: true` over lds `chapters/`: 30 `typed-result` and 46 `assigned-literal` findings in 40 files, mostly real but each a judgment call, so it is warn-only by default (`fail: false`).
  The allow comment needs a reason, on the line or the line before: `<!-- check-hardcoded-values: allow: <reason> -->`.
  It takes its git, diff, and file helpers from `check-common/diffscope.py` and its masking and math spans from `check-common/mdmask.py`, so keep `check-common` beside it.
  Its env vars use the `CHV_` prefix.
- `check-nested-resource-callouts/` (Python, stdlib only, gha#2470, from Ezra's question of 2026-12-15 about a Watch box inside `def-functional-programming` on Morrison-Lab/ifp's Pure Functions page) fails a `.videos` or `.reading` callout nested inside a div with an `#id`, since the callout then renders as part of the definition.
  It belongs in its own `_<stem>_videos.qmd` (or `_reading`) subfile, included right after the div it explains, as mcs and dsc lay it out.
  A wrapper with no id (`.content-visible`, `.panel-tabset`) is not a parent by itself.
  A callout is reported when a PR adds any line from its opening to its closing fence, moved lines are exempt, and a missing base skips rather than falling back.
  Measured 2026-12-15 with `whole-tree: true`: 14 hits in ifp before ifp#40 (all Watch boxes in definition, example, or remark divs), and none in mcs, dsc, ccds, or csci201, so it blocks by default (`fail: true`).
  The allow comment needs a reason, on the opening line or the line before: `<!-- check-nested-resource-callouts: allow: <reason> -->`.
  Its reference page holds the writer and reviewer instructions.
  It takes its git, diff, and file helpers from `check-common/diffscope.py` and its comment and code-span masking from `check-common/mdmask.py`, so keep `check-common` beside it.
  Its env vars use the `CNRC_` prefix.
- `check-informal-definitions/` (Python, stdlib only) takes its git, diff, and path-ignore helpers from `check-common/diffscope.py` (gha#1856), so keep `check-common` beside it.
  It still lists files with its own `git ls-files`, because that runs in the `path` directory rather than the current one.
- `check-merge-drops/` (Python) takes its path-ignore helpers from `check-common/diffscope.py` (gha#1856), so keep `check-common` beside it.
  It keeps its own git helper, because that runs in the `-C` directory, and its own boolean flag reader, because that warns on a value other than `true` or `false`.
- `check-typed-output/` (Python, stdlib only) takes its git, listing, and path-ignore helpers from `check-common/diffscope.py` (gha#1856), so keep `check-common` beside it.
  It keeps its own diff parser, because that also collects the deleted runs the moved-span exemption matches, and its own boolean flag reader, which warns on a bad value.
- `check-typos/` (Python) takes its path-ignore helpers and diff-header path decoding from `check-common/diffscope.py` (gha#1856), so keep `check-common` beside it.
  It keeps its own git helpers, because they run in the target directory and one raises with git's error text.
- `check-self-credits/` (Python, stdlib only) takes its git, diff, listing, file, and path-ignore helpers from `check-common/diffscope.py` (gha#1856), so keep `check-common` beside it.
- `check-phi/` (Python, stdlib only) takes its git, diff, listing, and path-ignore helpers from `check-common/diffscope.py` (gha#1856), so keep `check-common` beside it.
  It keeps its own binary-file test, and its walk of the tree for when `git ls-files` cannot run.
- `check-multipart-exercises/` (Python, stdlib only) takes its git, diff, file, and path-ignore helpers from `check-common/diffscope.py` (gha#1856), so keep `check-common` beside it.
- `check-note-sheet-rows/` (Python, stdlib only) takes its git, diff, file, and path-ignore helpers from `check-common/diffscope.py` (gha#1856), so keep `check-common` beside it.
- `check-static-figures/` (Python, stdlib only, gha#1822) flags an interactive figure with no static version, and a note sending readers to the HTML version (psw#568).
  It takes its git and file helpers from `check-common/diffscope.py` and its div and fence parsing from `check-one-div-per-subfile`, so keep the three directories together.
- `check-function-graphs/` (Python, stdlib only, gha#1838) flags a `#def-` div of a function of one or two scalar inputs with no graph inside it (psw#575).
  It imports `check-exm-figures`' figure test.
  That script loads `check-common` and `check-one-div-per-subfile`, so keep the four directories together.
- `check-key-equations-displayed/` (Python, stdlib only) takes its git calls and diff parser from `check-common/diffscope.py` and its code-span masking from `check-common/mdmask.py` (gha#1856), so keep `check-common` beside it.
- `check-serial-comma/` (Python, stdlib only) takes its git calls and diff parser from `check-common/diffscope.py` and its comment stripping from `check-common/mdmask.py` (gha#1856), so keep `check-common` beside it.
- `check-math-definitions/` (Python) takes its comment stripping from `check-common/mdmask.py` (gha#1856), so keep `check-common` beside it.
- `check-source-overlap/` (Python) takes its comment stripping from `check-common/mdmask.py` (gha#1856), so keep `check-common` beside it.
- `check-unexplained-contrasts/` (Python, stdlib only) takes its git, diff, file, and path-ignore helpers from `check-common/diffscope.py` (gha#1856), so keep `check-common` beside it.
- `check-restated-results/` (Python, stdlib only) takes its git, file, and path-ignore helpers from `check-common/diffscope.py` (gha#1856) and its diff arguments and parser from `check-write-idiom`'s engine, so keep both directories beside it.
- `check-page-length/` (Python, stdlib only) takes its git, diff, and path-ignore helpers from `check-common/diffscope.py` and its code-span pattern from `check-common/mdmask.py` (gha#1856), so keep `check-common` beside it.
- `check-split-solutions/` (Python, stdlib only) takes its git, diff, file, and path-ignore helpers from `check-common/diffscope.py` (gha#1856), so keep `check-common` beside it.
- `check-orphaned-images/` (Python) takes its git and path-ignore helpers from `check-common/diffscope.py` (gha#1856), so keep `check-common` beside it.
- `check-quarto-links/` (Python) takes its git and path-ignore helpers from `check-common/diffscope.py` and its code-span pattern from `check-common/mdmask.py` (gha#1856), so keep `check-common` beside it.
- `check-quarto-prose/` (Python, stdlib only) takes its path-ignore helpers from `check-common/diffscope.py` and its code-span pattern from `check-common/mdmask.py` (gha#1856), so keep `check-common` beside it.
  It keeps its own git and diff helpers, because they run in a target directory, raise on a git error, and split git's output on newlines alone so a lone carriage return does not shift line numbers.
- `check-unexplained-choices/` (Python, stdlib only) takes its git, diff, file, and path-ignore helpers from `check-common/diffscope.py` (gha#1856), so keep `check-common` beside it.
  With `model-settings` (off by default, gha#1428) it also warns, whatever `fail` says, about a number given to a model setting, such as `C=1e6`.
  `model_settings.py` lists the names: `CLEAR` ones count in any call, `SHARED` ones only in a call that `MODEL_CALL_RE` matches.
- `check-solution-citations/` (Python, stdlib only) takes its git, diff, file, and path-ignore helpers from `check-common/diffscope.py` (gha#1856), so keep `check-common` beside it.
- `check-nav-sync/` (Python, PyYAML, gha#2398) fails when a website's navbar menus and sidebar sections list different pages, order, or names.
  It reads the whole config file, since a page added to one list leaves the other list's lines untouched.
  It walks the YAML node tree, which keeps line numbers and repeated keys.
  It has no `base-ref` input, so `content-checks` does not run it: a site opts in with its own caller.
  Its env vars use the `NAVS_` prefix.
- `check-errata-label/` (Python, stdlib only, gha#2527) fails a PR that edits a published page and has neither the `errata` label with an `Errata:` line nor `Errata: none: <reason>`.
  A course site's Corrections page is built from that label and line (Morrison-Lab/csci201#204).
  An edit is a change to a page's words or code lines, so a new page, text moved to another file, and relinked or rewrapped prose pass.
  It reads the current description and labels through `check-common/prbody.py`, so its caller grants `pull-requests: read`.
  It has the shape that `content-checks` bundles, but does nothing there, because it fits only a site with a Corrections page.
  Its env vars use the `ERRL_` prefix.
- `check-search-shortcut/` (Python, stdlib only) takes its file listing and path-ignore helpers from `check-common/diffscope.py` (gha#1856), so keep `check-common` beside it.
- `check-format-output-files/` (Python, stdlib only) takes its file listing and path-ignore helpers from `check-common/diffscope.py` (gha#1856), so keep `check-common` beside it.
- `check-pr-size/` (Python, stdlib only) takes its git, listing, and path-ignore helpers from `check-common/diffscope.py` (gha#1856), so keep `check-common` beside it.
  It keeps its own `git check-attr` call, because that feeds the paths on standard input.
- `check-pr-concerns/` (Python, stdlib only) takes its git, listing, and path-ignore helpers from `check-common/diffscope.py` (gha#1856), so keep `check-common` beside it.
- `check-term-links/` (Python, stdlib only) takes its git, diff, and listing helpers from `check-common/diffscope.py` (gha#1856), so keep `check-common` beside it.
  Its `paths-ignore` still ignores what is under any pattern, not only under a bare directory.
- `check-removed-content/` (Python, stdlib only) takes its git calls, flag reader, and path decoding from `check-common/diffscope.py` (gha#1856), so keep `check-common` beside it.
  It keeps its own diff parser, because that also collects the removed lines with their old line numbers.
- `check-source-credits/` (Python, stdlib only, gha#2359) fails a PR whose description or commit messages name an outside source (an external URL, or a name after "adapted from" and similar) that no changed page credits.
  It reads the PR body like `check-removed-content`, and the PR's commits with `git log`, so its workflow checks out full history.
  It takes its git, diff, and path-ignore helpers from `check-common/diffscope.py`.
  It takes its comment and code-span masking from `check-common/mdmask.py`.
  It loads the own-works parser from `check-self-credits`, so keep the three directories together.
  Its env vars use the `CSRC_` prefix.
- `check-rubric-checklists/` (Python, stdlib only) takes its git, diff, file, and path-ignore helpers from `check-common/diffscope.py` (gha#1856), so keep `check-common` beside it.
- `check-single-ask-parts/` (Python, stdlib only) takes its git, diff, file, and path-ignore helpers from `check-common/diffscope.py` (gha#1856), so keep `check-common` beside it.
- `check-proof-statements/` (Python, stdlib only, gha#1351) flags two proof rules (psw#426):
  a proof inside a `content-hidden` wrapper for `revealjs`, in any file a PR adds a line to,
  and reasoning words ("so", "because", and others) on an added line inside a `#thm-`, `#lem-`, `#cor-`, or `#prp-` statement.
  gha#1491 removed the hidden-proof rule on a paraphrase that Ezra did not confirm (2026-11-11), and psw says to show every proof on the slides.
  It loads `check-write-idiom`'s engine like `check-avoided-words`.
  It sets `scan_file.wants_scope`, so `run_check` passes it the added-line set and reports its findings as returned,
  because the hidden-proof rule is file-level, not line-level.
  Its env vars use the `CPS_` prefix.
- `check-macro-expansions/` (Python, stdlib only, gha#1218) flags math on a line a PR adds that spells out what a shared macro says, such as `\sum_{i=1}^n` for `\sumin`.
  It builds the table from the single-line definitions in the macros file whose body has at least four tokens and is not an alias, turns `#1` into a wildcard (a repeated `#1` must match itself), and reports one finding per expression with every macro that has it.
  A transpose product (`\tp` and two placeholders, such as `\soprod`, `\oprod`, `\tprod`) is kept at any size, takes braced arguments, and is not reported mid-product,
  and a body that is one call of a product (`\stprod`) is also read as that product's body (Ezra, 2026-11-20, pds#478).
  So is a body of two or more macros that the file itself defines, such as `\diffvpredvar`'s `\diff\vpredvar` (gha#2000).
  A lone font wrapper (`\mathcal{H}`) is never flagged, and `exclude` (default `hist`) drops a macro whose body is also ordinary notation.
  It takes its diff model and Markdown masking from `check-common`, takes its math spans from `check-common/mdmask.py` (`math_spans`, shared with `check-precedence-parens`), and its env vars use the `CME_` prefix.
  It takes its git, file, and path-ignore helpers from `check-common/diffscope.py` (gha#1856), so keep `check-common` beside `check-write-idiom`.
  Measure a repository with `whole-tree: true` before turning `fail` on, and fix or mark the existing hits (`<!-- check-macro-expansions: allow: <reason> -->`) first.
  `Write $...$ for ...` (notation) and `Write down` pass, as do fences, spans, comments and front matter;
  `student-qmd/` (Python, gha#922) writes a self-contained student `.qmd`
  per assessment source and checks it against the source.
  The writer (`make_student_qmd.py`) and the checker
  (`check_student_qmd.py`) share `student_qmd_common.py`'s settings,
  include expansion and div-visibility rule, but not the div and comment
  removal:
  the writer removes by scanning lines, while the checker parses both files
  with `quarto pandoc` and compares the ASTs, so a line-scanning bug in the
  writer is not repeated in the check.
  Both take their code-span pattern from `check-common/mdmask.py` (gha#1856),
  so keep `check-common` beside `student-qmd`.
  Include expansion is the shared part the check cannot audit, which is why
  the selftest renders the fixture with Quarto itself and asserts which
  nested include it picked.
  Nested includes resolve against the top-level document's directory, as
  Quarto resolves them, not against the including file;
  an included file's own front matter is dropped with a warning for any key
  other than `filters`, because Quarto merges it rather than dropping it;
  a source whose answer sits in a misnamed div (`.solution`,
  `.answer`, ...) fails, since the assign filter passes such a div through;
  and a source whose answer sits in a raw HTML `<div class="sol">` fails in
  both the writer and the checker, with its file and line.
  Pandoc reads such a tag as the same div as `:::` syntax, so the assign
  filter hides it, while the writer removes only `:::` divs and would copy
  it into the student file.
  That refusal is shared (`raw_answer_divs`) rather than independent,
  because it has to hold with `check: false`;
  the checker's AST comparison still catches the leak independently when it
  runs.
  A `when-profile`/`unless-profile` value naming several profiles is refused
  in both the generator and the checker,
  since Quarto 1.10.18 compares the whole value as one name
  (measured: `when-profile="assign,solution"` shows under no profile)
  and a list-valued attribute can never match;
  `landing-page/` (Python, stdlib only) is action-only too: it writes a site root's `index.html` with the lab's four themes, the one copy for the course repositories that each carried their own `create_landing_page.sh`;
  `preview/`, `quarto-publish/`, `open-sync-pr/`, `build-dependency-graph/` (gha#1125), and `resolve-pr-info/` are action-only (the last
  two are shared internal helpers: `open-sync-pr` for push-and-open-PR used by `bump-submodule`,
  `sync-shared-fragments`, and `sync-upstream`; `resolve-pr-info` for PR branch/head-repo/fork lookup used by `ai-code-review`, `gemini`, and `dispatch-review`).
- `.github/workflows/` -- the `workflow_call` reusable workflows that wrap the
  composites (one per consumer-facing capability -- the shared internal
  `open-sync-pr` composite has no wrapper), plus the `claude.yml` and
  `claude-code-review.yml` reusable wrappers, and `_selftest.yml`, which
  exercises composites on every PR -- local `./` refs for pre-release
  capabilities, and `@v1` through the reusable-workflow wrappers for stable ones.
  `claude-bot.yml` and `claude-review.yml` are event-triggered workflows that run
  the Claude bot in this repo, not `workflow_call` wrappers.
- Several workflows have no corresponding root composite: `check-news.yml`,
  `summary.yml`, and `preview-deploy.yml` are `workflow_call` reusable workflows
  that wrap external actions; `cleanup-pr-previews.yml` is a self-contained
  `workflow_call` reusable workflow (inline shell logic, no external
  composite); `r-cmd-check.yml` wraps `r-lib/actions` check steps in two
  mutually exclusive jobs (full OS x R-version matrix, plus a
  hard-dependencies-only job) because the matrix, the job `if:`, and the
  optional Linux container are job-level and cannot live in a composite;
  `altdoc-multiversion-docs.yml` is also self-contained but pairs
  inline shell logic with the three internal composites below --
  `generate-altdoc-version-dropdown`, `generate-altdoc-landing-page`, and
  `resolve-altdoc-base-url` -- no
  top-level render/deploy composite of their own (the render+deploy sequence
  is inherently stateful/ordered, so splitting it into a separate composite
  the way `quarto-publish`/`preview` do would add indirection without reuse
  value, per the one-genuine-consumer-pattern reasoning in
  `shared/principles/README.md`'s "How the principles relate" section of
  `Morrison-Lab/ai-config`);
  `bump-submodule.yml`, `sync-shared-fragments.yml`, and `sync-upstream.yml`
  are `workflow_call` reusable workflows that call the shared internal
  `open-sync-pr` composite (`sync-upstream` merges an upstream repo's branch
  into a fork via `git merge --squash` -- which stays out of a `MERGE_HEAD`
  state so `open-sync-pr`'s `git switch -C` works -- then lets `open-sync-pr`
  commit the merge and open the PR);
  `request-dependabot-review.yml` similarly calls the internal
  `build-reviewer-args` composite (see below) for its reviewer-list
  split/trim logic; `slide-major-tag.yml` runs on dispatch, after a
  selftest workflow finishes on `main`, and on a schedule, only in this repo.
- `.github/actions/checkout-submodules/` -- a small shared composite reused by the
  reusable workflows.
- `.github/actions/parse-workflow-ref/` -- a small composite action that parses a
  `github.workflow_ref`/`github.job_workflow_ref`-shaped string
  (`owner/repo/.github/workflows/<file>@ref`) into its `repo`/`path`/`ref` parts,
  shared by every `claude-code-review.yml` and `claude-review.yml` step that
  needs to pick one of these strings apart instead of duplicating the `sed`
  logic inline. It has to be a composite action rather than a plain checked-out
  script (like `check-review-execution.sh` below) because some call sites run
  before any checkout has happened -- a composite action's own files are
  available via `uses:` regardless of checkout state, which a bare script path
  is not.

- `.github/actions/detect-pr-workflow-edits/` -- wraps
  `scripts/detect-pr-workflow-edits.sh`, which classifies whether a PR's
  changed-file list includes top-level `.github/workflows/*.yml` / `.yaml`
  (not `scripts/` nested under that directory, and not composite
  `action.yml` files).
  `claude-code-review.yml` uses it to restore
  default-branch workflow copies instead of skipping the review (gha#598);
  `dispatch-review.sh` uses it to skip review dispatch so default-branch
  dispatches do not preempt in-flight PR-head reviews or register check-runs
  on the default branch (gha#921).
  A missing `PR_CHANGED_FILES` variable fails closed (exit 2) rather than
  reporting a clean tree.
  Listing the PR's files goes through `list-pr-changed-files.sh`, which
  fails closed when GitHub's files endpoint returns fewer paths than the
  PR's `changed_files` count,
  reaches the 3000-file cap (gha#917;
  that endpoint caps at 3000 files;
  a 200 with a short list is not a complete tree),
  or targets a base branch other than the default branch (a stacked PR, gha#916;
  diffs against a non-default base branch omit workflow changes made in earlier stack layers).

- `.github/actions/restore-default-branch-workflows/` -- wraps
  `scripts/restore-default-branch-workflows.sh`, which deletes
  `.github/workflows/` then checks it out from `origin/<default-branch>`.
  A pathspec checkout alone does not delete a workflow the PR added, so
  the `rm -rf` is load-bearing (pinned by the suite's extra-file case).
  The script probes `git cat-file -e "$ref:.github/workflows"`;
  if the default branch has no `.github/workflows` tree (e.g. a repository's
  first workflow PR), it removes the PR's copy, drops the marker, and succeeds
  cleanly with an empty workflow directory (gha#904).
  On restore, it drops `.github/workflows/.restored-from-default-branch` so
  workflow-parsing test suites and audits skip with a notice rather than
  asserting against default-branch files (gha#765).

- `.github/actions/run-review-guard/` -- a thin composite-action wrapper around
  `check-review-execution.sh` (below), invoked from `claude-code-review.yml`'s
  "Fail the check if the review did not complete (attempt 1)" step (and again
  from its retry counterpart -- see `run-claude-review-attempt` below). #191
  tried to locate that script by resolving Morrison-Lab/gha's own repo/ref from
  `github.job_workflow_ref` and checking it out into a side directory, but
  that context var came back empty at runtime on real consumer runs even
  though the calling step passed it correctly (gha#196) -- the #191 fix was
  only unit-tested via the sed-parsing logic in isolation, never exercised
  end-to-end. `github.action_path` doesn't have that failure mode: a composite
  action's own files are always reachable through it regardless of how the
  calling reusable workflow was invoked, the same reasoning `parse-workflow-ref`
  itself relies on.
- `.github/actions/run-claude-review-attempt/` -- wraps the single
  `anthropics/claude-code-action` call `claude-code-review.yml` uses to review
  a PR (allowedTools/disallowedTools, the review prompt). Extracted into a
  composite action so `claude-code-review.yml` can invoke it a second time,
  unchanged, as a same-prompt retry when the first attempt completes without
  an SDK error but never states a verdict -- the "stub review" signature
  (gha#185): `check-review-execution.sh` surfaces this specific case via a
  `stub_review` output (through `run-review-guard`), and the workflow retries
  once before failing the check for real. Keeping the `claude-code-action`
  call itself in one place (rather than duplicating its ~100-line `with:`
  block between two near-identical steps) follows this file's own DRY
  guidance below. `claude-code-review.yml`'s "Resolve final review outcome"
  step is the single point that decides which attempt's output to use and the
  only step that actually fails the job when neither attempt produces a
  usable review -- both "Fail the check" steps are `continue-on-error: true`
  so a recovered retry doesn't leave the job red.
- `.github/actions/upload-review-execution/` -- resolves claude-code-action's
  `execution_file` output (with its temp-path fallback) and uploads it as a
  workflow artifact, in one composite action shared between attempt 1 and the
  `run-claude-review-attempt` retry above -- the same DRY rationale that
  motivated extracting that (much larger) composite action, just at a
  smaller scale (gha#201 review).

- `.github/actions/pack-review-payload/` -- writes the files
  `claude-code-review.yml`'s posting job needs (`payload.json` plus optional
  `review.txt` / `denied_tools.txt`) and uploads them as a workflow artifact
  (gha#580).
  The model job (`claude-review`) holds `contents: read` and cannot post;
  `post-review` downloads this artifact and holds
  `pull-requests: write` / `issues: write`.
  Located via `github.action_path` because callers checkout their own repo.
  `_selftest.yml` exercises it via a local `./` ref (`upload: false`);
  the reusable workflow's `@v2` call is the usual bootstrap gap until the
  tag slides.

- `.github/actions/build-quota-skip-notice/` -- wraps
  `scripts/build-quota-skip-notice.sh`, which renders the PR notice
  `claude-code-review.yml` posts on a graceful quota skip (gha#804).
  The guard already told three cases apart in the run log -- no secret
  configured, the API rejecting the first request at zero cost (gha#396), and
  a 429 part-way through a review that had spent real turns (gha#520) -- but
  the notice stated one disjunction for all of them, so after a mid-run 429
  it told a maintainer who had just repaired the secret that no secret was
  configured.
  `check-review-execution.sh` now emits `quota_reason` (`rejected-at-door`
  or `midrun-429`) and a single-line `quota_message` beside
  `quota_exhausted=true`, `run-review-guard` re-declares both as outputs,
  the pre-flight step emits `missing-secret`, `resolve-final` passes all of
  it through `env:`, `pack-review-payload` packs it, and the posting job
  hands it to this composite.
  Five things constrain any change to it.
  **The `run-review-guard` output block is the hop no offline test crosses.**
  A composite's step outputs are invisible to its caller unless re-declared
  in `outputs:`, and the first draft omitted that block, so every value
  arrived empty and the notice fell back to the old wording for both real
  cases while every script test stayed green.
  `run-review-job-split-tests.py` asserts that every
  `steps.<id>.outputs.<name>` the workflow reads from one of this repo's
  composites
  is declared in that composite's `outputs:`
  (gha#806 widened the check from the `fail-check*` prefix alone
  to every in-repo composite the workflow reads,
  and made a read naming an undeclared step id
  a failure instead of a skip).
  **The message is redacted before it leaves the guard.**
  A door rejection is exactly where the SDK quotes credential context (the
  gha#686 entry above records one), and the comment is not masked, so the
  message runs through the same chain `denied_tools` does -- one jq
  `def redact:` prelude (`redact_jq`) shared by both, rather than a second
  copy of five patterns.
  `run-fixture-tests.sh` builds token-bearing door and mid-run fixtures at
  run time and asserts both the log line and the `quota_message` output
  carry `***` on each path; a `_selftest.yml` `uses: ./` call against the
  door fixture is what proves the `value:` mappings themselves.
  **The headline always begins `Claude review skipped`**, because
  `classify-review-delivery.sh` keys on that phrase; its test suite
  generates a body per reason from the real builder so the two cannot drift.
  **An unrecognized or empty reason renders the pre-gha#804 disjunction**
  rather than erroring, so a guard at an older tag still gets a notice.
  **And `quota_message` is API-authored free text**, so it takes the same
  `env:` route `denied_tools` does (gha#541).
  The guard writes it `key=value`, as it does `denied_tools`, which is safe
  because the same file collapses it to one line two lines earlier; the two
  downstream re-emissions (`resolve-final` and `Load review payload`) use the
  delimiter form, because their single-line guarantee lives in another file.
  The builder collapses it again before rendering, so a newline in it cannot
  escape the blockquote.
  `run-build-quota-skip-notice-tests.sh` pins the per-reason wording, the
  negative claims (a mid-run 429 must not say no secret is configured), the
  verbatim message, and the collapse step's run-id capture;
  `run-fixture-tests.sh` asserts `quota_reason` and `quota_message` per skip
  fixture (including a multi-line door message, the only fixture that can
  see a broken door-path extraction) and that a passing run carries no stale
  reason.

- `.github/actions/extract-total-cost/` -- wraps
  `scripts/extract-total-cost.sh`, which extracts `total_cost_usd` from a
  claude-code-action execution-output file's last `result` event. `claude.yml`
  calls it once, right after "Run Claude Code", and both its
  comment-posting steps ("Post Claude's response if no code was committed"
  and "Finalize PR for issue trigger") read the shared
  `steps.cost.outputs.cost` -- a single extraction instead of duplicating the
  jq filter at both call sites (gha#219 review finding 1).
- `.github/actions/sum-costs/` -- wraps `scripts/sum-costs.sh`, which sums two
  (each optionally empty) `total_cost_usd` values. `claude-code-review.yml`'s
  "Sum attempt costs" step calls it once, combining the initial attempt's
  cost with the gha#185 stub-retry attempt's cost when one ran, so the
  arithmetic has offline test coverage instead of being an inline `awk`
  one-liner only exercised by a live two-attempt review run (gha#219 review
  finding 5).
- `.github/actions/detect-review-request/` -- wraps
  `scripts/detect-review-request.sh`, which decides whether a comment/review
  body is an explicit `@claude review` request.
  `claude.yml` calls it twice: once on the trigger comment, and once (via its
  `bodies-file` input) on every comment posted after the trigger, for the
  late-arrival rescan.
  Those two paths previously each carried their own copy of the pattern -- one a bash
  regex, one a `jq` `test()` -- which is how they drifted apart, and how a
  consumer ended up adding a local dispatch job that double-dispatched every
  plain `@claude review`
  ([UCD-SERG/serodynamics#277](https://github.com/UCD-SERG/serodynamics/issues/277)).
  Two things to know before widening the pattern: a **false positive is the
  expensive error**, because `match == 'true'` suppresses `claude.yml`'s "Post
  Claude's response if no code was committed" step, so a misfire swallows the
  answer to a question the user actually asked -- which is why the lead-ins
  between `@claude` and `review` are a closed set of function words
  (`please`, `can/could/would/will you`, `kindly`, `pls`/`plz`) rather than "any few
  words".
  **Both sides of `review` need that closed set, not just the lead-in.**
  gha#341 constrained only what may precede the keyword, which left
  `@claude can you review this and fix the failing test?` matching: the object
  of `review` names a topic to examine, so the comment is a question for the
  agent, and dispatching it suppressed the answer.
  So a second closed set governs what may follow -- deictic references to the
  PR under discussion (`this`, `the latest changes`, `again`) and trailing
  politeness -- and the request must then end its line (gha#346).
  That is also what keeps `review` a whole word, so the older
  `[^[:alnum:]]|$` guard against `@claude reviewer` is gone rather than
  duplicated.
  The trade is that a pure review request with an unlisted object
  (`@claude review the changes I just pushed`) now self-reviews instead of
  dispatching, which is the cheap error by the same asymmetry.
  Both known cases are pinned in the test table, so widening `TAIL_WORD` to
  recover them stays a deliberate decision.
  A third portability note sits alongside the jq one below: the script
  normalizes CRLF with `tr -d '\r'` because GitHub delivers comment bodies
  with CRLF and the pattern anchors on a bare newline.
  The `sed 's/\r$//'` it replaced only worked under GNU sed -- BSD/macOS sed
  reads `\r` as a literal `r` -- and the composite probes `base64 -d` vs `-D`
  for the same reason.
  And `bodies-file` takes **base64-encoded lines**, not raw or
  NUL-separated ones: comment bodies are multi-line, and `jq --raw-output0`
  needs jq 1.7 while `runs-on` is a consumer-settable input, so a runner with
  jq 1.6 would have failed into the `|| :` fallback and silently reported "no
  late review".
  The composite decodes those lines into a **pipe**, NUL-separated, and the
  script reads stdin -- never argv.
  Linux caps a single argument at `MAX_ARG_STRLEN` (131072 bytes)
  independently of the far larger aggregate `ARG_MAX`, while GitHub allows
  65536-*character* comments, which in mostly-4-byte UTF-8 is 256 KiB.
  So one emoji-heavy comment from any non-bot commenter fails `execve` with
  E2BIG, and under the composite's `set -euo pipefail` that reddens the whole
  calling job over an optional late-dispatch nicety (caught in gha#341's
  review; the test table's oversized-body case is the regression guard).
  Finally, the script does not match the raw body: it pipes each one through
  `scripts/strip-non-invoking-markup.sh` first, which removes blockquote
  lines, fenced code blocks, indented code blocks, and inline code spans.
  All four are standard Markdown for "this is a literal string, not
  something I mean", and treating them as text meant a comment *documenting*
  the accepted phrasings dispatched a review by quoting them (gha#344).
  It tracks CommonMark closely rather than approximately, because the two
  directions of error land on different callers: under-stripping dispatches a
  review off quoted text, while over-stripping drops a genuine request in the
  mention gate that shares the script (gha#342).
  Four things constrain any change to that stripper.
  A code span becomes the placeholder word `elided` rather than being
  deleted, because deleting it lets its neighbours close up into a request
  the author never wrote: a span sitting between the mention and the keyword
  would collapse into a dispatch.
  The placeholder also has to be letters that no caller's pattern accepts,
  which rules out the obvious `[code]` -- `code` is one of the `TAIL_WORD`
  alternatives, so the placeholder itself would have completed a match.
  And a code span is closed by a backtick run of *equal* length, so the scan
  measures runs rather than matching `` `[^`]*` `` -- that pattern matches the
  empty span between the two opening backticks of a ```` ``...`` ```` span
  and leaks the contents through, the same bug the Tests section records for
  `check-new-line-breaks`'s `strip_inline_markup`.
  Third, the span scan runs over the **whole body at once**, not per line,
  because a span may contain a line break -- CommonMark closes it on the next
  run of matching length wherever that appears.
  That is also why indentation limits matter rather than being tidied away:
  a fence is capped at three spaces of indentation at both ends, so trimming
  indentation wholesale before the close test let a 4-space-indented
  delimiter (which is fence *content*) close the block early, and four
  columns after a blank line opens an indented code block in the first place.
  The blank-line precondition on that last one is load-bearing: without it an
  indented list continuation would be stripped, which drops a genuine
  request.
  Fourth, **never write an interval expression (`{m,n}`) into that awk.**
  `mawk` is Debian's and Ubuntu's *default* `awk`, selected through the `awk`
  alternatives link, so any image that has not installed and selected another
  implementation resolves `awk` to it.
  `mawk 1.3.4 20240123` aborts the whole process on an interval ---
  `REcompile() - panic: values still on machine stack` --- rather than
  returning a verdict, so the abort is absorbed into a `false` for every
  input and a genuine review request is silently never dispatched.
  This defect was fixed in gha#457 (formerly tracked by gha#448 and gha#451):
  `strip-non-invoking-markup.sh` previously read
  `if (bare ~ /^#{1,6}([ \t]|$)/) return 1`.
  Always express the CommonMark 1-6 heading limit as `^#+([ \t]|$)` plus a length
  check (or `^##?#?#?#?#?([ \t]|$)`) rather than using interval quantifiers like `{1,6}`.
  Two things make this regression risk easy to miss.
  `_selftest.yml` is green on `main` throughout, so whatever awk the
  `ubuntu-latest` runner provides does not hit the panic --- which is not a
  claim about *which* awk that is, since `actions/runner-images`'
  `Ubuntu2404-Readme.md` names neither `mawk` nor `gawk`, and a container's
  own `readlink -f /usr/bin/awk` reports only that container.
  The guarantee stops at that runner either way: `runs-on` is a
  consumer-settable input, so a consumer whose runner resolves `awk` to
  `mawk` would get the abort if interval quantifiers were reintroduced,
  which is the same portability class as the three notes above.
  And bracketing the braces (the fix for a *literal* `{}` that mawk misreads
  as an interval) does not help here: the interval is the thing being asked for,
  so express the limit as a length check or unrolled quantifiers instead.
  Also, `detect-review-request.sh` previously swallowed stripper failures inside
  `if` condition evaluations (gha#451); body normalization now evaluates
  `strip-non-invoking-markup.sh` outside `if` constructs so script failures propagate
  under `set -e`, and `claude.yml` step `Detect @claude review request` carries
  `continue-on-error: true` so workflow runs tolerate stripper/engine failures safely.
  It lives in its own script rather than inline because the same constructs
  gate whether the agent runs at all (gha#342).
- `.github/actions/detect-bot-mention/` -- wraps
  `scripts/detect-bot-mention.sh`, which decides whether a body carries an
  `@claude` mention that is actually addressed to the bot rather than quoted
  while writing about it.
  `claude.yml` calls it from a cheap `mention-filter` job, for all four
  reactive events, and gates the expensive agent job on that job's
  `proceed` output (gha#554).
  It shares `strip-non-invoking-markup.sh` with `detect-review-request`
  (gha#342).
  **Its bias is the opposite of that script's, and the two must not be
  harmonized on this point.**
  There a false positive suppresses the agent's reply to a real question, so
  the matcher is deliberately narrow; here a false negative means a genuine
  request is silently ignored, so the gate answers "run" whenever *any*
  mention survives stripping, and treats an empty result (the step did not
  run, or failed) as "run" too.
  That is also why the matching stays plain-substring and case-insensitive,
  mirroring the `contains()` call it backs: a word-boundary rule would buy
  very little and risk exactly the false negative this bias rules out.
  The caller-side job `if:` and `mention-filter`'s own `if:` still test the
  raw body, because a GitHub expression cannot strip Markdown, so a quoted
  mention still starts the filter job (a billed runner minute).
  What it no longer starts is the expensive `claude` job: no caller checkout,
  no model invocation, no review re-dispatch.
  An allowlisted `issues.assigned` event is exempt from the mention check
  (gha#552) and still proceeds with no mention anywhere in the issue.

- `.github/actions/report-push-failure/` -- wraps
  `scripts/classify-push-failure.sh`, which reads a failed `git push`'s output
  and names the failure kind (`workflows-permission`, `push-protection`,
  `non-fast-forward`, `other`, plus `no-push-attempt` which the composite
  assigns when no log exists) plus advice for it.
  The composite adds what the script deliberately leaves out: it redacts any
  credential git echoed back in the remote URL, emits the `::error::`,
  generates a `git format-patch` of the commits that could not be pushed, and
  comments all of it on the issue or PR.
  `claude.yml` calls it from two steps, one per push site -- "Push PR branch
  if Claude committed" and "Push branch for issue trigger".
  That second one is a step this PR split out of the old combined push-and-
  finalize step, so the push's own outcome can gate the finalize that follows
  it.
  Three things to know before changing it.
  The redaction is not belt-and-braces: Actions masks secrets in a **run log**
  and not in a **comment body**, so without it the push token would be
  published rather than starred out -- which is also why `dry-run` exists, so
  `_selftest.yml` can assert the redaction holds against a real call.
  The classifier keys on the `refusing to allow ... to create or update
  workflow` clause rather than on the trailing scope name, because GitHub
  words that tail differently per credential: a GitHub App is rejected for
  lacking the `workflows` **permission**, a PAT for lacking the `workflow`
  **scope**.
  And the fenced blocks in the comment body measure the longest backtick run
  in their content and open with one more, the same reasoning
  `strip-non-invoking-markup.sh` uses -- a patch that touches a Markdown file
  carries ``` lines of its own, which a fixed three-backtick fence would let
  close the block early.
  Two further behaviours are load-bearing rather than incidental, both found
  by gha#361's review.
  A **missing** push log is reported as the `no-push-attempt` kind rather
  than skipped: the calling step can die before its push (the auto-commit
  sweep, the fork lookup), and since `claude.yml` gates its response-post
  step off on that same failure, standing down here would leave the thread
  with no comment at all -- the exact outcome gha#360 exists to prevent.
  And the patch is truncated by reading a **file**, never a pipe:
  `printf ... | head -c` leaves printf writing to a closed pipe once head has
  its bytes, so any patch past the ~64 KiB pipe buffer raised SIGPIPE, which
  `pipefail` promotes to the pipeline's status and `set -e` turns into an
  aborted report -- losing the comment precisely for the large patches that
  most need preserving.
  Two more, from gha#361's second round.
  A rejection carrying GitHub secret-scanning markers (`GH013` and friends)
  gets its patch **suppressed** rather than posted: those commits carry the
  secret the push was blocked to contain, so rendering them into a public
  comment -- or the run log -- would republish it, and Actions' masking does
  not apply because a scanned secret is commit content rather than a
  configured `secrets.*` value.
  **That suppression is a second output, `withhold-patch`, decided
  independently of `kind` -- do not re-key it on `kind`.**
  `kind` is a first-match chain, so it answers "which explanation does the
  reader get", one rejection and one story.
  Whether the commits may be published is a different question, and tying it
  to `kind` made it answerable only for whichever clause happened to win: a
  push that both edits a workflow file *and* carries a secret matches the
  workflows-permission clause first, so a kind-keyed gate never fired and
  the patch went out with the live credential in it (round 5).
  The markers are therefore tested on their own, before the chain, and the
  composite gates publication on that -- erring toward withholding, since a
  needless withhold costs a re-run while a published credential cannot be
  recalled.
  When the markers fire but another kind wins, the classifier appends the
  no-patch explanation to that kind's advice, so the omission is never
  silent.
  And the byte budget bounds the **whole body**, not just the patch: the log
  gets a fixed slice and the patch takes the remainder, because capping only
  the patch let a verbose rejection carry the total past GitHub's comment
  limit on its own, which 422s the post and drops the report entirely -- the
  silent-thread outcome gha#360 exists to prevent.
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
  CLAUDE.md's "A canceled review skips require-review gracefully" documents for
  `claude-code-review.yml` (gha#585). (Added after the "Default
  Gemini Project" API-key suspension incident, 2026-07-30, gha#379 -- see the
  Tests section below for the offline coverage and the `_selftest.yml`
  end-to-end proof.)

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

- `.github/actions/classify-review-verdict/` -- wraps
  `scripts/classify-review-verdict.sh`, which classifies an extracted review
  text as clean or not and emits `clean` and `verdict` (gha#812).
  It exists for the reason every other composite here does, and the reason is
  worth stating because the bug it fixes was invisible in this repo: the
  posting job of the reusable `claude-code-review.yml` runs in the CONSUMER's
  checkout, which carries none of this repository's script tree, so the plain
  `run: bash .github/workflows/scripts/...` form that #790 shipped exited 127
  in every consumer repo.
  The failure was maximally confusing there, since the reviewer had already
  posted a clean verdict: `post-review` went red on the classify step and
  `require-review` and `require-clean-verdict` cascaded from it, so a PR with
  an approving review read as a failed review pipeline
  (measured on ucdavis/bcs#876, run 33622719245).
  `_selftest.yml` exercises it through two real `uses: ./` calls, one
  Ready-for-merge and one Needs-more-work, asserting BOTH outputs on each:
  `clean` alone is a boolean that a composite hardcoding its outputs would
  also satisfy, so the second call is what proves the passthrough carries the
  script's real answer (gha#813 review).

- `.github/actions/quote-mentions/` -- wraps
  `scripts/quote-mentions.py`, which puts each `@name` outside code in a comment's text into a `<code>` element (gha#2656).
  GitHub reads a cross-reference such as `@mcs:thm-append-length` as a mention of the user `mcs`, and that person asked the lab to stop.
  `claude-code-review.yml` calls it between reading the verdict and posting, and `report-opencode-run` runs the script on the body it composed.
  `antigravity-review/run_antigravity.py` imports the script for its review body and inline comments.
  Gemini posts its own comments, so only the prompt of `gemini-code-review.yml` guards them (gha#2666).
  All four review prompts ask for code spans.
  The script covers the reviews that miss one.
  It writes `<code>` rather than backticks, because a stray backtick in the text can pair with a new one and set the name free again,
  and a line of raw HTML shows backticks as they are.
  When it is unclear whether a line is code, it wraps the name: a needless `<code>` is only ugly, and a missed name reaches a stranger.
  The names in `KEEP` (`claude`, `codex`, `copilot`) are left alone, since a review may address a bot.
  A new step that posts text a model wrote needs the same call.

- `.github/actions/check-credential-shape/` -- wraps
  `scripts/check-credential-shape.sh`, which decides whether a configured API
  credential secret is structurally usable as an HTTP `Authorization` header
  value.
  `claude-code-review.yml` calls it from a pre-flight step, before the review
  spends anything (gha#686).
  Three things constrain any change to it.
  **The rule is INTERIOR whitespace, not any whitespace.**
  A header value may carry none at all, so the strictest reading would reject a
  trailing newline too --- which `gh secret set < file` produces routinely, and
  which consumers may well be running on successfully today if the action trims
  before sending.
  Rejecting that turns a hardening change into an outage, and the asymmetry runs
  one way: a missed detection costs the badly-worded `hard-error` comment
  consumers already get, while a false detection blocks review entirely.
  **The verdict is "every configured credential is unusable", never "some
  credential is".**
  Which of the two secrets `claude-code-action` actually sends is its own
  precedence rule rather than something this workflow knows, so blocking while a
  well-formed alternative is configured would be a guess.
  The selftest's mixed good/bad case is what pins that, and it is the one case
  that passes under a narrowed verdict while every other case still passes.
  **It never repairs the value.**
  The observed case was 2931 characters on 62 lines, which is not a token with a
  stray newline but different content entirely, so stripping the whitespace would
  send a credential nobody chose and turn a nameable configuration defect into an
  opaque rejection.
  It fails fast and names the remedy instead.
  The detail line it emits reaches a PR comment, so it carries counts and a
  position and never any part of the value --- the same figures the SDK's own
  rejection message already prints.

- `.github/actions/select-claude-token/` -- wraps
  `scripts/select-claude-token.sh`, which picks the first usable Claude OAuth
  token from an ordered list (gha#2297).
  `claude-code-review.yml` and `claude.yml` call it before any model call,
  with `CLAUDE_CODE_OAUTH_TOKEN` (which may hold several tokens, one per line)
  followed by the optional `CLAUDE_CODE_OAUTH_TOKEN_2` to `_5`.
  Two rules constrain any change to it.
  **It must not be able to block a run that would have worked without it.**
  One candidate is returned with no probe, and when no candidate answers, the
  first is returned, so the worst case is the behavior from before it existed.
  **It reads `api_error_status`, not `.is_error // ...`.**
  jq's `//` treats `false` as empty, so that form read every successful probe
  as missing (caught by the suite's first run, the gha#511 trap again).
  The probe runs the Claude Code CLI itself, in an empty home directory, so it
  reads no settings and cannot collide on a shared runner home (gha#1704).

- `.github/actions/build-reviewer-args/` -- wraps
  `scripts/build-reviewer-args.sh`, which splits a comma-separated reviewers
  list into a JSON array of trimmed, non-empty usernames.
  `request-dependabot-review.yml` calls it once to build its `gh api -f
  reviewers[]=...` arguments, so the split/trim logic has offline test
  coverage instead of only being exercised by a live Dependabot PR (gha#253
  review: a bare `IFS=',' read -ra` doesn't trim whitespace, so `"alice,
  bob"` sent an invalid `reviewers[]= bob` and failed the job).

- `.github/actions/install-gha-scripts/` -- copies named scripts out of
  `.github/workflows/scripts/` into a runner temp directory and outputs that
  directory, so a reusable workflow can call one from inside a `run:` block.
  The deliberate exception to the wrap-and-run shape every other helper here
  uses: `ai-code-review.yml`'s candidate loop makes its decision *inside* a
  shell loop over a dynamic agent list, and a composite cannot be invoked
  mid-loop, so the alternative was inlining the matcher beyond the reach of the
  offline table tests this repo relies on for exactly that class of logic
  (gha#362).
  It resolves via `github.action_path` for the same reason `run-review-guard`
  does.
  Two behaviours are load-bearing: a name carrying a path separator is refused
  rather than sanitized, since every real caller names a bare filename; and a
  missing script is an error rather than a silent no-op, which would leave the
  calling loop invoking a file that is not there.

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
- `.github/actions/generate-altdoc-version-dropdown/` and
  `.github/actions/generate-altdoc-landing-page/` - Python composites wrapping
  the scripts `altdoc-multiversion-docs.yml` needs (rewrite the navbar
  "Versions" dropdown; generate the root redirect landing page, and -- when
  the `legacy-paths` input is set -- a root `404.html` redirecting retired
  version directories to their replacements, gha#301). Ported from
  `d-morrison/rpt`'s bespoke `.github/scripts/` copies, generalized to derive
  the docs base URL and default branch from the caller's own context instead
  of a hard-coded repo (see `UCD-SERG/serocalculator#504`). Both invoke
  `.github/actions/resolve-altdoc-base-url/resolve_base_url.py` directly via a
  `github.action_path`-relative path (the `build-reviewer-args` idiom
  described above) rather than nesting a `uses: ./...` step -- a relative
  local path inside a composite action resolves against the top-level
  workflow's own checkout, not the repo the enclosing composite was fetched
  from, so a nested `uses:` step would fail to find `action.yml` for any real
  consumer (gha#284 review). Sharing the script this way still gives both
  composites one source of truth for the base-URL derivation instead of each
  carrying its own copy. Within `generate-altdoc-landing-page`, its two
  generator scripts (the landing page and the gha#301 legacy-path `404.html`)
  share `_site_output.py` for the `OUTPUT_DIR`/`DOCS_BASE_URL` plumbing they
  both need -- including the `site-root` default, which has to agree with
  `action.yml`'s own `output-dir` default and is asserted to by a test rather
  than left to a comment (gha#303 review). `generate-altdoc-version-dropdown`
  likewise splits its version-labeling and navbar-rewriting helpers into
  `navbar_version.py` (gha#307): those are pure functions, so they get unit
  tests, while importing the script itself would run its whole top-level flow
  (git lookups, a required `DOCS_BASE_URL`). That module also owns the two
  label suffixes (`" (stable)"`, `" (dev)"`), so the menu's own label is
  built in the same shape as the entries it sits above rather than drifting
  into a second format. The *version* in that label can still differ from
  the `(dev)` entry's, and deliberately does on a PR preview: the label
  comes from the rendered checkout's own `DESCRIPTION` (`local_version`),
  while the `/dev/` entry always names the default branch's version
  (`dev_version`, read from `origin/<default-branch>`). A PR that bumps
  `DESCRIPTION` therefore shows its own version in the navbar while the
  menu still points `/dev/` at what is actually deployed there -- both
  correct, since the reader is looking at the PR's build, not `/dev/`.

- `.github/actions/inject-canonical-urls/` -- wraps
  `inject_canonical_urls.py`, which adds a `<link rel="canonical">` to every
  indexable page of a rendered altdoc/Quarto tree before
  `altdoc-multiversion-docs.yml` deploys it (gha#332).
  That workflow publishes the same site to `/dev/`, `/latest-tag/`,
  `/vX.Y.Z/`, and `/pr-preview/pr-<N>/`, so without this every page exists N
  times with nothing naming the authoritative copy.
  Four things constrain any change to it.
  A canonical is emitted **only when the target exists**: the composite reads
  the pages currently under `/latest-tag/` off the deploy branch
  (`git ls-tree`, the same interrogation the `/latest-tag/` bootstrap step
  already does) and a page with no counterpart there self-canonicalizes,
  because a canonical pointing at a 404 asks the indexer to credit a page that
  is not there -- strictly worse than emitting none.
  PR previews get `noindex` rather than a canonical, since a preview is
  ephemeral and is not the authoritative copy of anything.
  `404.html` is excluded from the indexable set, as canonicalizing the page
  served for missing URLs would point every miss at a real page.
  And the verification pass re-**reads** the files rather than trusting the
  insertion pass's own report, because an off-by-one in the insertion index
  produces a plausible log and a broken page; only a re-read separates them.
  The step is wired in after every `subdir=` assignment and before every
  deploy, which is load-bearing rather than incidental -- placed earlier (the
  obvious spot, right after the sibling "Report an issue" rewrite) `env.subdir`
  is not yet set, so the self-canonical fallback silently receives an empty
  path.

- `.github/actions/bump-dev-version/` and `.github/actions/check-dev-version/`
  -- composite actions wrapping `description-version.R`'s pure
  `read_version`/`versions_equal`/`bump_dev_version` logic via the
  `github.action_path`-relative pattern described above (the
  `build-reviewer-args` idiom), since `bump-dev-version.yml` and
  `version-check.yml` are reusable workflows referencing this repo's own
  scripts and cannot rely on their caller's checkout containing them.
  `bump-dev-version` bumps the dev-version counter (the 4th `.90NN`
  component of `DESCRIPTION`'s `Version:`) and hands off to
  `open-sync-pr@v2`; `check-dev-version` fails a PR whose `DESCRIPTION`
  differs from the base branch's at all, inverting the older
  `RMI-PACTA/actions`-derived `version-check.yaml` copies each repo used to
  carry, so no PR branch ever holds a competing version to conflict on
  (gha#390).

- `.github/actions/check-tag-drift/` -- composite action wrapping
  `check-tag-drift.sh` (which sources shared `resolve-major-tag.sh`, also used by
  `slide-major-tag.yml`) via `github.action_path`, deriving the active major tag from the
  latest semver release tag (`vX.Y.Z`) and emitting a GitHub Actions notice and job summary when
  `main` has unreleased commits ahead of the major tag (gha#309).

- `examples/` -- caller stubs consumers copy into their own repos.
- `README.md`, `CHANGELOG.md` -- top-level project docs;
  `REVDEPS.md` --
  lists registered downstream consumer repos. Every PR that

  changes user-facing behavior should add a **changelog fragment** under
  `changelog.d/` (a `<slug>.<category>.md` file -- see `changelog.d/README.md`)
  rather than editing `CHANGELOG.md` directly, so parallel PRs never conflict on
  the same `## [Unreleased]` lines. `changelog.d/assemble.sh` collates the
  fragments into `CHANGELOG.md` at release time. This is not CI-enforced
  (`require-changelog.yml` was removed).

When editing a consumer-facing capability, change the composite (`<name>/action.yml`,
plus its helper script if one exists) and keep the wrapping reusable workflow and its
`examples/<name>.yml` stub in sync. Internal-only composites (like `open-sync-pr`)
have no wrapper or example stub to update. New `.github/workflows/` changes are
exercised by `_selftest.yml`; because brand-new actions aren't at the `@v1` tag
yet, the selftest runs them via the local `./<name>` ref until release.

**Migrating a consumer's bespoke workflow to a reusable one here needs a
feature-by-feature diff, not just a structural read.** A reusable capability
can look like a superset of the bespoke version it replaces -- more inputs,
more hardening, more edge-case handling -- while still missing one specific
step the bespoke version had, because that step covered something the
reusable capability's original author's own repos never needed. Read the
bespoke workflow line-by-line and confirm each step (not just each job) has
an equivalent in the composite/reusable version before treating the
migration as drop-in; don't infer parity from the reusable version's inputs
table or its being "the canonical, more capable version" in general. When a
gap turns up, file it upstream (here) and defer that one file's migration
rather than silently dropping the feature or hand-duplicating it in the
consumer's stub. ([`UCD-SERG/serocalculator#548`](https://github.com/UCD-SERG/serocalculator/issues/548)/[#549](https://github.com/UCD-SERG/serocalculator/pull/549):
`test-coverage.yml` looked like a straightforward superset of
serocalculator's bespoke `test-coverage.yaml` -- same coverage measurement,
same testthat-output and failure-artifact steps -- but was missing the
JUnit-report upload to Codecov Test Analytics (`codecov/test-results-action`)
the bespoke version also did; gha#234 tracks closing that gap, and the
consumer left that one file unmigrated in the meantime rather than lose the
feature.)

**A new composite action cannot gain its first `@v2` caller in the same PR
that introduces it, and whether that bites depends on whether the caller is
dogfooded here.** A `uses:` ref is resolved when the job is *prepared*, before
any step runs and before any step-level `if:` is evaluated, so a reference to
`Morrison-Lab/gha/.github/actions/<new-action>@v2` fails the whole job with
`Can't find 'action.yml' ... @v2` until `@v2` is advanced past the merge --
even when the step is gated on `failure()` and would never have run.

The Tests section's `build-reviewer-args` paragraph records the same
bootstrapping gap, and treats it as a coverage limitation: that workflow's
own reusable layer cannot be exercised end to end until the tag advances.
That reading is right there, because `request-dependabot-review.yml` only
runs on Dependabot PRs, so nothing goes red in the meantime. When the new caller
is something `_selftest.yml` invokes through a local `./` ref on every PR
(`check-links.yml` is the one that does), the gap stops being a coverage
footnote and becomes a red check on every PR in the repo, with no way to fix
it inside that PR: a relative local path is not a workaround either, since
inside a reusable workflow it resolves against the *caller's* checkout
(gha#284).

So split the work: land the action plus its non-dogfooded callers first, and
migrate a per-PR-dogfooded caller in a follow-up once the tag has moved.
(gha#326: `check-links.yml`'s migration and `website-publish.yml`'s
dogfood job were both cut from that PR for this reason and landed in gha#327,
after `links / link-checker` went red on exactly this.)

**A brand-new capability that ships at a tag newer than `@v1`** (because `@v1`
was frozen before it existed -- see `slide-major-tag.yml` / the Versioning
section of `README.md`) needs its major tag updated at two distinct kinds of
site, not just the obvious one:

1. **Capability-specific refs** -- the new capability's own caller stub
   (`examples/<name>.yml`) and reference-page example
   (`website/reference/<name>.qmd`).
2. **Blanket-rule prose** -- any general "pin every reference to `@v1`"
   statement elsewhere (`README.md`'s Versioning section,
   `website/workflows.qmd`) needs an exception clause, even though it never
   names the new capability.

Grep the repo for `@v1` rather than relying on memory of where it appears.
Missing either kind surfaces as a workflow-not-found error for consumers who
copy that spot literally (gha#148, caught across two review rounds).

**When narrowing an already-fixed blanket claim, re-grep the WHOLE repo after
every edit --
not just the files you already know about.** The same versioning

convention gets restated in multiple, independently-worded spots: not just
once per file, but in separate sections of the *same* file (e.g. `README.md`'s
`## Versioning` section and its nested `### Pinning third-party actions`
subsection both needed the same `@v1`/`@v2` exception clause), and across sibling
pages that all describe the tag scheme (`website/index.qmd`'s nav blurb,
`website/versioning.qmd`, `website/workflows.qmd`, `CLAUDE.md`'s own "About
this repo"). Fixing the first instance you find and moving on invites the
reviewer to find the next one in a later round -- gha#181 took six review
rounds to fully sweep this exact pattern (`@v1`/`@v2` scoping) because each
fix only searched the files already in the diff. Before considering a
versioning-prose fix complete, `grep -rn "@v1\|@v2"` (or whatever pattern is
narrowing) across the **entire** repo, not just the files already touched.

**That rule is not about versioning, and its own wording is what hides
that.**
Every example above names `@v1`/`@v2`, and the closing sentence says
"versioning-prose fix", so a sweep of some *other* repeated string does not
read as covered -- and the identical failure then repeats verbatim.
The `d-morrison/gha` -> `Morrison-Lab/gha` retarget hit it twice: one pass
missed `website/_quarto.yml` entirely, and gha#374's own first pass left five
more live sites, four of them the exact categories that PR was fixing
elsewhere (the generated-consumer-PR-body link, the "not `d-morrison/gha`'s
own tree" comment).
Read it as applying to any repeated string being retargeted -- an owner, a
URL, a tag, a renamed input -- and grep for that string rather than for
`@v1`.

**A completeness claim in a changelog fragment is the one claim neither a
reviewer nor a check can verify from the diff, so it needs the grep before it
ships.**
"The last stale `X` references are gone" is an assertion about the *tree*
rather than about the diff, so a reviewer reading the diff has nothing to
check it against, and no CI job tests it either.
It also reads as settled, which is what stops anyone from re-running the grep
later.
So when a fragment claims a sweep is complete, run the whole-repo grep and
either make the claim true or enumerate the carve-outs explicitly.
gha#374's review caught exactly this, citing the paragraph above as the
governing principle -- which is the evidence that the rule was right and only
its stated scope was too narrow.

**Adding a new `workflow_call` input to an existing reusable workflow** needs
its own doc sync at two sites beyond the workflow file itself, or the input
is invisible to a consumer skimming the docs:

1. **`README.md`**'s per-workflow table row's "Key inputs" cell.
2. **`website/reference/<name>.qmd`**'s Inputs table, plus a commented usage
   line in its `## Example` block.

`website/workflows.qmd`'s table is generated from the workflow's own
`workflow_call` inputs at render time, so it needs no edit (gha#1862).
Grep the repo for the workflow's filename (e.g. `claude-code-review.yml`)
across `README.md` and `website/reference/` rather
than assuming only one needs the update. Caught across four review rounds on
gha#161 -- the fix for round 2's finding (missing composite) surfaced round
3's finding (docs out of sync), whose fix left one more untouched table row
that round 3 flagged as out-of-scope, fixed anyway before round 4 confirmed
clean.

**Widening a job's trusted-author `if:` gate to admit a new event type needs
a three-way audit across everything that decides something about the new path,
not just the gate itself.**
A productive audit of one direction is not evidence that other directions are
clean (gha#552/#553):

- **Downstream -- steps in the same job** whose `if:`/`env:` read event-shaped
  context (`github.event.issue.number`, `github.event.comment.body`, etc.).
  A step that looks safely scoped -- e.g. gated on a
  `steps.dedup.outputs.skip != 'true'` flag -- can still run and fail under the
  newly-admitted event, because that flag was never set for it either;
  the flag and the missing context are two independent gaps, and fixing the
  top-level `if:` closes neither.
  Grep the same job for every step reading event context and add the same admit
  condition (or an explicit exclusion) to each one.
  (gha#245/#246: widening `claude.yml`'s job `if:` to admit
  `workflow_dispatch`/`schedule` left two post-steps --
  `Acknowledge @claude mention` and `Post Claude's response if no code was
  committed` -- still ungated for those events;
  both ran and attempted `gh issue comment ""` on every unattended run, one
  failing visibly, contrary to the PR's own prompt text claiming no post-step
  would post a reply.
  Caught by review, not by the author's own initial self-check.)

- **Upstream -- the caller-side job `if:`** in `examples/` and in this repo's
  own dogfood caller workflows.
  A reusable workflow is never invoked if the caller's gate doesn't admit the
  event, and the new input is then silently inert for any consumer following the
  docs (gha#552 review: adding `dispatch-on-assignee` left `examples/claude.yml`'s
  gate dropping `issues.assigned` runs before the workflow could see them).

- **Sideways -- sibling branches of conditionals referencing the event**
  predating the new case (prompt text, `format()` ternaries, step names).
  (gha#552 review: the prompt's opening ternary told every assignment run it was
  "triggered by an @claude mention", which for that path does not exist.)

### Tests

`check-phi/tests/test_detectors.py` is a pytest suite pinning each PHI detector's
positive and negative behavior. Run it with `python3 -m pytest check-phi/tests/ -q`;
CI runs it as the `phi-tests` job in `_selftest.yml`. There's no broader unit-test
harness -- most capabilities are validated end-to-end by `_selftest.yml`, running
against this repo itself or small throwaway fixtures (stable capabilities via
`@v1`, pre-release ones from local source).

`check-new-line-breaks/tests/test_check_new_line_breaks.py` is a pytest suite
covering the sentence-splitter/block-detector functions directly and, via
small throwaway git repos (`tmp_path` fixtures, generated at test time --
nothing committed), the diff-scoping behavior itself: a newly-added
multi-sentence line is flagged, a pre-existing one in an untouched line is
not, and a diff that can't be computed skips rather than falling back to a
whole-tree scan.
gha#825's working-tree-aware scope has its own cases: an uncommitted
violation is flagged under `auto` scope with the same-bytes committed case
as its control, a clean tree of either kind still reports the examined
line/file count, `NLB_SCOPE=committed` forces the old behavior even when the
tree is dirty, and a base branch that advances after the current branch
diverged is still not flagged, pinning that the merge-base anchor is
unchanged.
gha#1007 adds a merge-ref case: on a merge commit built the way GitHub builds
`refs/pull/N/merge`, `HEAD^1` scopes the check to the PR's own line, and a
stale `base.sha` control also flags the line the base gained afterwards.
`check-new-line-breaks/tests/test_block_rules_and_report.py` covers the rules for what is not prose, the command-line flags, and the GitLab report (gha#1927).
Its near misses are the cases to keep:
a skip that is too wide hides prose, so where Pandoc's Markdown and GitHub's disagree, the scanner aims to read the line as prose.
Before widening a skip, compare it with `quarto pandoc -t json` on random pages.
Run both with
`python3 -m pytest check-new-line-breaks/tests/ -q`; CI runs them as the
`new-line-breaks-tests` job in `_selftest.yml`, alongside a `new-line-breaks`
job that exercises the real composite (`base-ref` diff mode) against this
repo's own tree, the same "local composite, not yet the `@v1`-pinned
reusable-workflow chain" precedent `phi` uses above.

**Running that check locally before a push used to prove nothing about files
you had not committed yet, and it reported them as clean rather than as
unchecked -- fixed by gha#825 (`NLB_SCOPE`, default `auto`).**
`_added_line_numbers` (called from `find_violations`) used to always diff
`"$base_ref"..."HEAD"`, so its population was the **commit graph** -- a
staged file was invisible to it, and an untracked one doubly so.
Nothing in the output distinguished "checked, no violations" from "there was
nothing to check", which made it misread rather than merely miss:

```bash
git add -A
NLB_BASE_REF=origin/main python3 check-new-line-breaks/check-new-line-breaks.py
# before gha#825: No lines missing semantic breaks. (it examined zero added lines)
```

Now the check widens its own scope when it detects one is needed: with
`NLB_SCOPE` left at its default of `auto`, a working tree or index carrying
changes to a matched file is diffed against the merge base directly (folding
staged and unstaged content into one diff), and a clean tree -- CI's own
state, always -- keeps the old committed-only diff.
Either way, every run now prints how many added lines and files it examined
and under which scope, so a run over zero lines reads differently from a run
that examined everything and found nothing:

```bash
NLB_BASE_REF=origin/main python3 check-new-line-breaks/check-new-line-breaks.py
# -> Examined 3 added line(s) across 2 file(s) (scope: working tree).
```

A brand-new **untracked** file is a disclosed gap even under `auto`/
`worktree` scope: plain `git diff` never shows untracked content, so stage it
(`git add`) to be examined -- the same one-command fix committing used to be
for everything.
`NLB_SCOPE=committed` forces the old, CI-matching behavior explicitly, for a
local run that wants to reproduce exactly what CI will see.
The ref itself needs no special care in either scope: the merge base of
`base_ref` and `HEAD` is resolved once, explicitly, via `git merge-base`, so
`NLB_BASE_REF=origin/main` means what the `new-line-breaks` job's own
merge-base SHA means, and a base branch that has advanced since the current
branch diverged does not widen what gets checked.
Measured on gha#544, before this fix: a local run over a staged changelog
fragment reported clean, and CI flagged three lines in that same file on the
very next push.
That was the general verify-the-right-artifact trap in
[`Morrison-Lab/ai-config`](https://github.com/Morrison-Lab/ai-config/blob/main/shared/workflow/verify-the-right-artifact.md)
wearing local clothes: the working tree was an adjacent artifact to the one
the instrument actually read, and checking it thoroughly was still checking
the wrong thing.
The same reasoning still applies to the other diff-scoped checks here --
`check-phi` takes a `base-ref` with no working-tree awareness of its own, and
`check-secrets` scans history -- so neither can see an uncommitted change.

**A second, independent way that check reports clean over content it never
examined: `NLB_GLOBS` defaults to `*.md`, unless overridden.**
The trap above is about *which commits* the check sees.
This one is about *which files*, and it is wider than it looks.

`check-new-line-breaks.py` reads
`globs = os.environ.get("NLB_GLOBS", "*.md").split() or ["*.md"]`, and the
composite exposes that as a `globs` input.
In this repo, `_selftest.yml`'s `new-line-breaks` jobs pass `globs: '*.md *.qmd'`
and `check-diff-scoped.sh` defaults `NLB_GLOBS` to `*.md *.qmd` (gha#750),
so newly-added prose across the 53 `.qmd` pages under `website/` is scanned.
Composite descriptions in `action.yml` and workflows remain outside the check's
population.

That is worth stating because this repo's own review checklist (item 7,
"Suggest semantic line breaks in prose") names "action descriptions"
explicitly, so the written rule and the instrument that would enforce it
disagree about scope, and only the prose says so.

It also defeats the obvious negative control.
Appending a deliberate two-sentence line to a `.qmd` and re-running the
checker prints `No lines missing semantic breaks` --- which reads as "the
control failed, so the checker is broken" rather than as "that file is not in
the population":

```bash
# after committing a two-sentence line into a .qmd
NLB_BASE_REF=origin/main python3 check-new-line-breaks/check-new-line-breaks.py
# -> No lines missing semantic breaks.        (the .qmd was never scanned)

NLB_GLOBS='*.md *.qmd' NLB_BASE_REF=origin/main \
  python3 check-new-line-breaks/check-new-line-breaks.py
# -> ::error file=...qmd,line=122::Line packs more than one sentence: ...
```

So set `NLB_GLOBS` explicitly to the extensions your diff actually touches
before trusting a direct local run of `check-new-line-breaks.py`, and read a
silent run as a question about the population rather than as a pass.

The reproduction above runs against any checkout and needs no history: pick
any `.qmd`, commit a two-sentence line into it, and compare the two
invocations.
That is the form to trust, because the case that prompted this paragraph is
**not** reproducible, for a reason worth naming.
gha#748's diff was entirely `.qmd` and `.yml`, and its `action.yml`
description did carry a packed line -- but the pre-push adversarial review
caught it, the fix was amended into the first push, and the merged commit is
therefore clean under every glob.
Following the process this file recommends is what erased the evidence for
it.
So do not read gha#748 as a citation you can check; the merged diff shows
nothing, which is the correct outcome rather than a contradiction.
Widening the checked set to `.qmd` in CI and `check-diff-scoped.sh` landed in gha#750.

**A third way, and the one the two above cannot warn you about: the local run
and the CI run are the same script under a DIFFERENT configuration.**
The two lessons above are about a check whose population is narrower than you
assumed.
This one is about a check whose population is narrower than *CI's*, which is a
different question and has the opposite tell -- there is no default to
misread, because the default is exactly what makes the local run wrong.

`_selftest.yml`'s `phi` job passes
`PHI_DETECTORS: ssn,mrn,dob,csv_phi_header,study_id,phone,email`.
`check-phi`'s own default omits `phone` and `email`.
So running `check-phi/check-phi.py` locally with no environment exercises five
detectors where CI exercises seven, and its `No PHI-like content detected`
is a true statement about a smaller question than the one CI asks.

Measured on gha#763: a local diff-scoped run reported clean, and CI failed on
four `phi:email` hits in the same diff -- a fixture's synthetic
`GIT_AUTHOR_EMAIL`, which the two missing detectors exist to find.
The remedy was one `phi-allow` comment per line, following the precedent in
every other `tests/` script here, rather than adding `preview/tests/**` to the
job's `PHI_PATHS_IGNORE`: these fixtures carry no PHI-shaped content by design,
so the directory stays scanned.

The general form is worth stating, because it reaches every capability here
whose selftest job overrides an input: **read the job's `with:` block before
trusting a local run of the script it calls.**
`check-diff-scoped.sh` inherits this for most checks (though it defaults
`NLB_GLOBS` to `*.md *.qmd`), invoking each check with the caller's environment.

```bash
# Not the composite's defaults -- the ones the `phi` job actually passes.
PHI_DETECTORS='ssn,mrn,dob,csv_phi_header,study_id,phone,email' \
  PHI_BASE_REF=origin/main PHI_FAIL=true python3 check-phi/check-phi.py
```

The suite also covers the gha#336 clause check (a long line carrying a
mid-line semicolon, as a proxy for SemBr rule 5), including that it is
**on by default** -- and pins the two defaults that are declared in three
places at once.
`_DEFAULT_CLAUSE_BREAKS`/`_DEFAULT_CLAUSE_MIN_LENGTH` in the script are the
single source, but `action.yml` and
`.github/workflows/check-new-line-breaks.yml` each re-declare them for their
own inputs, so a parametrized test reads both YAML files and asserts they
agree with the script -- the same gha#303 precedent that pinned
`generate-altdoc-landing-page`'s `site-root` default rather than leaving it
to a comment.
The first draft of #336 proved why: `find_violations()` kept a stale `False`
default while `classify_line()` and `main()` had moved to `True`, and only
the test caught the drift.
That test parses the YAML with a line scan rather than a YAML library,
because the `new-line-breaks-tests` job installs only pytest.

**A selftest step that sets no `fail:` cannot prove the input reached the
script, however it is worded.**
`_selftest.yml`'s `new-line-breaks` job does call the composite a second time
with `clause-breaks: 'false'`, and that is worth having as a real `uses:`
exercise -- but `main()` now returns 1 by default when violations are found (NLB_FAIL defaults to true),
so the step fails on findings rather than proving whether a specific input arrived or was dropped.
What actually pins the `env var -> main() -> exit code` path is a set of
pytest cases that set `NLB_FAIL=true` around a real `main()` call on a
throwaway git repo, asserting exit 1 with the clause check on and exit 0 both
with `NLB_CLAUSE_BREAKS=false` and with the length gate raised past the line.
(gha#337 review round 2: the step's original comment, and this paragraph,
both claimed the step proved the plumbing; neither could.)
Round 3 added the converse caveat, since "cannot prove the input arrived" is
not "proves nothing": the step still pins that `action.yml` parses and that
the opt-out code path runs to completion, which is why it stayed rather than
being deleted as dead weight.
Round 5 narrowed that caveat in turn -- it had also claimed the step pins
that the input is *declared*.
Declaration is pinned by the defaults-agreement test instead, which reads each
YAML file for the input's `default:` and fails outright when there is none
(gha#337 review round 5).

**Markup stripping is where this check's false verdicts come from, in both
directions.**
The clause check keys on a semicolon in the *stripped* line, so every pattern
in `strip_inline_markup` decides two things at once: whether a `;` is prose,
and whether the line is long enough to look at.
Both of gha#337's round-3 findings were one pattern each.
A code-span pattern of `` `[^`]*` `` matches the empty span between the two
opening backticks of a ```` ``...`` ```` span, so an N-backtick span kept its
contents and a `;`-separated shell command read as prose -- the exact case
the stripping exists to remove.
And a bare-URL pattern of `https?://\S+` runs to the next whitespace, so a
`;` immediately after a URL was deleted along with it, silencing a genuine
break.
The rule that catches both: a pattern must remove the construct and nothing
adjacent to it, so backreference a delimiter's opening run rather than
matching to the next one, and stop a URL before trailing sentence
punctuation.

**The sentence regex has two independently-breakable halves, and a fix to
one does not touch the other.**
`_SENT_BREAK_RE` is `[.!?]` plus a **closing-character class**, then
whitespace, then a **lookahead** at what starts the next sentence.
Each half fails silently and in the same direction -- a missed boundary means
the line reads as one sentence, so the check passes it clean.
gha#397 was the closing class omitting `*` and `_`, which swallowed every
`**Claim.** Explanation.` line.
Measured on 2026-08-03, adding the two characters took the multi-sentence lines
detected across `Morrison-Lab/ai-config`'s Markdown from 2837 to 3398, and
across this repo's from 719 to 784 --- increases of 19.8% and 9.0% *over the old
counts*.
Stated as a share instead, which is the figure that says how much was hidden:
the 561 lines `ai-config` gained are about one in six of what the fixed check
finds (561/3398 = 16.5%).
Those two denominators are easy to mix up, and only the second answers "how much
was the blind spot hiding".
Note also that at that measurement the lookahead half still missed a whole
class of sentence, so 3398 was itself an undercount and the true hidden share
was lower still --- which is an argument about the size of the number, not
about whether it is worth fixing.
That gap was gha#389: the lookahead required ``[A-Z"'`*\[]`` and so missed a
sentence opening with a bare lowercase identifier (`renv restored the
lockfile.`), the exact shape our prose writes most.
gha#425 closed it with a second branch, `_SENT_BREAK_LOWER_RE`, that accepts a
lowercase follower under two structural guards that share the work rather than
one lookbehind carrying all of it.
Get the division of labour exactly right, because this block is the map future
widenings are read against, and three review rounds on gha#425 corrected earlier
guesses here --- each attribution below is what a mutation test (remove a guard,
see which case starts splitting) actually shows, not what reads plausibly.
The `(?<=[a-z][a-z])` lookbehind requires two lowercase letters immediately
before the terminal punctuation.
It is the guard that refuses a single-letter initial (`U.S.`, the `.` follows
`S`), a dotted abbreviation (`a.m.`, the `.` follows `.m`), a one-letter token
(`option a.`), a digit- or version-ending token (`plan9.`, and `v2.1.` at a
clause end where the `.` does have a following space), *and* the ellipsis
(`wait... foo`): the only dot with a following space is the third, and the two
characters before it are both dots, so the lookbehind fails there.
The branch also has no closing-character class at all, so the terminal `[.!?]`
must be immediately followed by whitespace --- which is what keeps mid-sentence
emphasis (`**critical.** yet`) and a quoted or parenthesized fragment (`he said
"stop." then`) on one line.
Separately from both guards, an *internal* decimal or version dot (the `.` in
`0.9012` or `v2.1` between the digits) never reaches a split attempt at all,
since it has no following space for the `\s+` to match.
A closing class was tried on the lowercase branch and removed.
The uppercase branch safely carries emphasis and quote closers --- #397 *added*
`*`/`_` to its class so a `**bold.**` sentence end is caught rather than
swallowed --- because its uppercase-follower lookahead still refuses a
mid-construct lowercase continuation.
The lowercase branch's follower is lowercase, so any closer would fire on
exactly those mid-construct cases (`"stop." then`, `**critical.** yet`) and
re-introduce an over-split, which is why it has no closing class at all.
So when either branch is widened, ask what the *other* guards now block before
concluding the construction is covered --- and pair the widening with a
negative case, since the guards are each other's backstops.
The lowercase branch also made the pre-existing abbreviation list reachable for
lowercase forms (`3 sec. then`), and getting that right took three review
rounds because the abbreviation protection reaches both branches by default:
`_ABBREV_RE` runs once, up front.
The trap each round hit is that an abbreviation edit made for one branch
silently regresses the other --- dropping `No` un-split `Item No. Three` on the
uppercase branch, then registering every lowercase form un-split
`It took 300 ms. The next ...` on it too.
The disambiguator is the follower's case: a lowercase unit before a lowercase
word (`3 sec. then`) is mid-sentence, but before an uppercase word
(`300 ms. The`) it is a genuine boundary that must still split.
So gha#425 protects the conventional-case abbreviations on both branches
(`No.`, `Sec.`, unchanged from before), and protects the lowercase forms in a
*second* pass (`_ABBREV_LOWER_RE`) applied only after the uppercase branch has
run --- so the lowercase forms suppress the lowercase branch without ever
reaching the uppercase one.
That second list excludes `no` (a lowercase `no.` is the word, and should
split) and adds `min`/`hr`/`hrs`; it is curated rather than exhaustive, so an
unlisted lowercase abbreviation before a lowercase word can still false-split
on this check.
The uppercase branch has the mirror case: an uppercase initialism before a
capitalized word, as in `the U.S. Supreme Court`.
`_INITIALISM_FOLLOW_RE` protects the initialism's dots only before a listed
word that almost never opens a sentence (`Supreme`, `Dept`, `Govt`,
`Geological`; gha#1927), so `the U.S. Then it grew` and
`the U.K. Court records show` still split.
Before adding a word to `_INITIALISM_FOLLOWERS`, ask whether it opens
sentences: `Court`, `Congress`, `Army`, and `Bank` were left out because they do,
so `the U.S. Congress` still false-splits, which is the accepted cost.
Emphasis between the two (`**U.S.** Supreme Court`) is not matched either.
The whole regex is duplicated in `Morrison-Lab/ai-config`'s
`scripts/semantic-line-breaks.py`, the reformatter this check is the detector
half of, so a fix to either is owed to the other (porting gha#425's fix there
is tracked in Morrison-Lab/ai-config#1212).

**gha#999 taught the check to skip math and citation locators, and each
skip has a guard that keeps it from hiding prose.**
A skip fails in the quiet direction, because a line the check does not read
is a line it passes.
So every widening below is paired with the guard that bounds it, and with the
case that turns red when the guard is removed.

A citation locator such as `[@h, p. 331]` no longer ends a sentence.
The protection is `_LOCATOR_RE`, a bare `p.` followed by whitespace and a
digit, applied beside `_ABBREV_RE` rather than added to it.
`sec.`, `ch.`, `chap.`, `eq.`, `fig.`, `vol.`, `no.`, `para.`, their plurals, and `bk.`
get the same protection in either case, under the same digit rule and at the same cost (gha#2042, gha#2303).
`p` stays out of the abbreviation list because `Plot variable p. Then fit it.`
must still split.
The accepted cost is that a sentence ending in a bare `p.` before one that
opens with a digit stays on one line, and
`test_page_locator_protection_needs_a_digit_follower` pins that cost
deliberately, so changing it is a decision.

An HTML comment's punctuation is neither a sentence end nor a clause break
(gha#2324), so a pragma's reason may hold a `;`.
`_sub_comments` reads only a comment closed on its own line,
and skips a `<!--` that is escaped or inside a code span.

Inline `$...$` math is stripped before the clause check, so a `;` between
math arguments is not a clause break.
`_MATH_RE` follows Pandoc's `tex_math_dollars` rule: the opening `$` takes no
space after it, and the closing `$` takes no space before it.
Two guards keep currency out of it.
A closing `$` followed by a digit closes nothing (`(?!\d)`), so in
`$5-$10;` the semicolon stays visible.
An escaped `\$` neither opens nor closes math, by one lookbehind on each side.
Multi-line `$$ ... $$` blocks are skipped as TeX: an odd count of `$$` on a
line toggles the block, and a blank line ends it, as Pandoc allows no blank
line inside one, so a stray `$$` cannot hide the rest of the file.
A line that opens a block after text stays prose, and so does prose after a
closer, unless that tail starts with `{` (an attribute block such as
`{#eq-...}`).

Raw TeX math environments (`equation`, `align`, `alignat`, `gather`,
`multline`, `flalign` and `eqnarray`, each with an optional `*`) are skipped
up to their matching `\end{...}`.
The opener may follow a blockquote or list marker, or end a line of prose,
and in that last case the opener's own line stays prose.
Three guards bound the openers.
**The line-end anchor** (`_TEX_MATH_ENV_TAIL_RE`, the opener followed only by
whitespace) is what stops an environment named mid-sentence or inside a code
span from opening one.
**The `$$` guard** applies to that same line-end form: an opener ending a line
that carries `$$` is left to the display-math handling, so
`$$\begin{align}` does not open a second, unterminated block inside the
first.
A line-start opener is not covered by it.
**The display-math guard** ignores any opener inside a `$$` block, for the
same reason.

Nine mutations were each confirmed to turn a named case red:

1. dropping the `(?!\d)` digit rule
   (`test_hyphenated_price_range_is_not_inline_math`);
2. dropping the line-end anchor (both cases of
   `test_tex_environment_named_in_prose_opens_nothing`);
3. dropping the `$$` guard
   (`test_display_math_wrapping_a_tex_environment_keeps_later_prose`);
4. dropping the display-math guard
   (`test_tex_opener_inside_display_math_opens_nothing`);
5. disabling the page-locator protection (both `test_page_locator_*` cases);
6. letting a blank line leave a `$$` block open
   (`test_unclosed_display_math_ends_at_a_blank_line`);
7. letting a blank line leave a raw environment open
   (`test_unclosed_tex_math_environment_ends_at_a_blank_line`);
8. dropping the escape lookbehind on the opening `$`
   (`test_escaped_dollar_cannot_open_inline_math`);
9. dropping the escape lookbehind on the closing `$`
   (`test_escaped_dollar_cannot_close_inline_math`).

The last two survived the suite #999 shipped with.
Its only escape case, `\$5; ... \$6`, is decided at its closing `\$6` by the
digit rule, so it pinned neither escape guard, and removing either one changed
no verdict.
Each of the two cases added for them is reachable by one guard alone.

Four limits are accepted rather than fixed.
A blank line ends a raw environment, as a guard: without it a missing
`\end{...}` would hide the rest of the file.
That one errs toward reading TeX as prose, since Pandoc's `raw_tex` carries
an environment across a blank line, so lines after the blank are checked.
The other three are lines the check passes without reading.
Prose after `\end{...}` on the same line goes unchecked, since that whole
line is skipped.
A bare opener that happens to end a line of prose hides the lines after it,
up to the next blank line, as an environment would.
And a stray `$$` in the middle of prose does the same, since an odd count
opens a block.

`check-typed-output/tests/test_check_typed_output.py` is a pytest suite over
the fence parser, both detectors, and both scopes (throwaway git repos in
`tmp_path`, nothing committed).
CI runs it in the `typed-output` job in `_selftest.yml`, followed by real
`uses: ./check-typed-output` calls: a blocking run over this repo's own
`*.md *.qmd` (which carry no typed output), a blocking diff-scoped run over
the PR, a blocking run over a staged page with typed output that must fail,
a diff-scoped run against `HEAD` that must also fail (proving `base-ref`
arrives) and one with no base that must skip (proving `diff-scoped` does),
and three more over that page that must pass, one per input a wiring typo
would silently drop (`paths-ignore`, `patterns`, `globs`).
An invalid `patterns` expression exits 2 even in warn-only mode, rather than
being dropped, so a typo cannot switch the comment detector off.
The cases to keep if the suite is ever trimmed are the ones pinning a
Pandoc attribute-form fence (`{#lst-id .python ...}`) as a python fence --
the first draft read only a leading class and missed two of
`Morrison-Lab/mln`'s occurrences -- and the merge-base anchor, which is
the one mutation no other case caught.

`check-informal-definitions/tests/test_check_informal_definitions.py` is a pytest
suite over Quarto div stack parsing, bold defining terms, `\eqdef` / `\triangleq`
operators outside def divs, display-math naming sentences, nested section heading
scopes, inline code span exclusions, directive comments, and diff scoping.
CI runs it in the `informal-definitions` job in `_selftest.yml`.

`check-literal-math-letters/tests/test_check_literal_math_letters.py` is a
pytest suite over the math tokenizer, the file parser and the diff scoping
(throwaway git repos in `tmp_path`, nothing committed).
CI runs it in the `literal-math-letters` job in `_selftest.yml`, followed by
real `uses: ./check-literal-math-letters` calls: a call over the PR's own added
lines, then, over a staged page with a literal letter, a warn-only call that
must pass, a blocking call that must fail, a diff-scoped call against `HEAD`
that must also fail (proving `base-ref` arrives), a call with no base that must
skip (proving the skip is not a whole-tree fallback), and two that must pass,
one per input a wiring typo would silently drop (`paths-ignore`, `globs`).
The cases to keep if the suite is trimmed are the negative ones, each of which
turns red under a named mutation: a letter in a code fence (and in a tilde
fence, and in a longer fence holding a shorter one), in a code span, in
`\text{}`, in a `.notation` div (including one nested inside, and one that ends
before the next paragraph), in an HTML comment, in front matter, and in a
macro definition all pass; `$5k-$10k` is currency, not math; a line that is
only moved is not new; an unchanged line next to a changed one is not
reported; and an empty or unresolvable `base-ref` skips.
Eighteen mutations were confirmed to turn a named case red rather than assumed
to, each applied to a copy of the package and confirmed to have changed it:
code fences never opening, code spans left unmasked, text-like arguments not
skipped, the `.notation` skip, HTML comment masking, front-matter skipping,
macro-definition skipping, the `allow` and `ignore-file` directives, diff
scoping (all findings kept), the moved-line exemption, an empty `base-ref`
falling back to the whole tree, an unresolvable `base-ref` not skipping,
hunk counts ignored (so an added line starting `++` plus a space reads as a file header),
`fail` defaulting to true, `paths-ignore` ignored, a blank line leaving a
display block open, and the currency lookahead on the closing dollar sign.
Three survived the first draft of the suite, and each was a test aimed at the
wrong line: the moved-line case moved a line that git diffed as a different
change, the blank-line case used a prose line whose only single letter was the
expected one, and the currency case had no letter inside the span the mutation
would have wrongly opened.
The defaults for `globs` and `fail` are declared in the script, `action.yml`
and the reusable workflow, so a parametrized test reads all three and asserts
they agree (the gha#303 precedent).

`check-local-macros/tests/test_check_local_macros.py` is a pytest suite over
what counts as a definition, what is skipped (code fences and spans, HTML
comments, front matter, `%` comments, the `allow` comment), the override rule
(a library macro is allowed, an unknown name is flagged, no library means
unchecked) and the diff scoping (throwaway git repos in `tmp_path`).
CI runs it in the `local-macros` job in `_selftest.yml`, followed by real
`uses: ./check-local-macros` calls over a staged page that defines a macro:
a warn-only call that must pass, a blocking call that must fail, a diff-scoped
call against `HEAD` that must also fail (proving `base-ref` arrives), a call
with no base that must skip, and two that must pass, one per input a wiring
typo would silently drop (`paths-ignore`, `globs`).
The defaults for `globs`, `override-files` and `fail` are declared in the
script, `action.yml` and the reusable workflow, and a test asserts they agree.

`check-fform-paren/tests/test_check_fform_paren.py` is a pytest suite over
the f-form reading, what is flagged and what is not (a bare `\paren{`, a macro
with no f form, the f form itself), the skips (code fences and spans, HTML
comments, front matter, the `allow` comment), the diff scoping (throwaway git
repos in `tmp_path`), the missing-macros-file skip through `main()`, and the
defaults the script, `action.yml` and the reusable workflow must agree on.
CI runs it in the `fform-paren` job in `_selftest.yml`, followed by real
`uses: ./check-fform-paren` calls over a staged macros file and page.
Five mutations were confirmed to turn a named case red: matching nothing,
dropping the f-form condition, dropping the moved-line exemption, never
opening a code fence, and treating a missing macros file as readable.

`check-iterate-subscripts/tests/test_check_iterate_subscripts.py` is a pytest suite over
the flagged forms (a bare index, a braced index, `t`, `t-1`, `\iter+1`, both default symbols),
the unflagged ones (`\iterpoint`, a number index, `k` by default, a coordinate such as `{t,j}`, a longer macro name, an escaped backslash),
the skips (fences, spans, comments, front matter, the `allow` comment), the diff scoping with moved lines,
`main()`'s blocking default, its `CIS_FAIL=false` warn mode, and the defaults the script, `action.yml`, and the reusable workflow must agree on.
CI runs it in the `iterate-subscripts` job in `_selftest.yml`, followed by real
`uses: ./check-iterate-subscripts` calls over a staged page.

`check-ball-neighborhoods/tests/test_check_ball_neighborhoods.py` is a pytest suite over
the flagged forms (every norm and absolute-value spelling, `\left`/`\right`, a subscript, `\lt`, `\le`, `\leq`),
the unflagged ones (no difference, a leading minus, two distances compared, `>`, `\ge`, `=`, a number first operand, a difference inside a group, a conditioning bar),
the skips (fences, spans, comments, front matter, the `allow: <reason>` comment), the diff scoping with moved lines,
`main()`'s blocking default, and its `CBN_FAIL=false` warn mode.
CI runs it in the `ball-neighborhoods` job in `_selftest.yml`, followed by real
`uses: ./check-ball-neighborhoods` calls over a staged page.

`check-raw-operatorname/tests/test_check_raw_operatorname.py` is a pytest suite over
the flagged forms (a braced name, the starred form, a single-character name, a command as the name, and inline and display math),
the unflagged ones (`\operatornamewithlimits`, `\mathrm{len}`, text outside math, and macro definition lines),
the skips (fences, spans, comments, front matter, and the allow comment, whose reason is required),
the diff scoping with moved lines, the skip with no base, the whole-tree mode,
`main()`'s blocking default, its warn mode, and the defaults that the script, `action.yml`, and the reusable workflow must agree on.
CI runs it in the `raw-operatorname` job in `_selftest-content-checks.yml`, followed by real
`uses: ./check-raw-operatorname` calls over a staged page.

`check-coef-subscripts/tests/test_check_coef_subscripts.py` is a pytest suite over
the flagged terms (letters, products, and `\text` words, in inline and display math) and the coefficient each message gives,
the unflagged ones (the intercept, indexed covariates, powers, functions, macros, a lone generic `x`),
the skips, the allow comment on a line and before a display equation,
the diff scoping with moved lines, the skip with no base, the whole-tree mode, `CNC_MACROS`,
and the defaults that the script, `action.yml`, and the reusable workflow must agree on.
CI runs it in the `coef-subscripts` job in `_selftest-content-checks.yml`, followed by real
`uses: ./check-coef-subscripts` calls over a staged page.

`check-precedence-parens/tests/test_check_precedence_parens.py` is a pytest suite over
both rules, what bounds an operand (a set-builder colon, a quantifier's comma, `\left( ... \right)`, `\paren{}`, a thin space `\,` that is not a comma),
the unflagged arrows, an aligned row's leading `\iff`, the skips, the diff scoping with moved lines,
the blocking default of `main()`, its warn mode, and the defaults that the script, `action.yml`, and the reusable workflow must agree on.
CI runs it in the `precedence-parens` job in `_selftest.yml`, followed by real
`uses: ./check-precedence-parens` calls over a staged page.

`check-double-inequalities/tests/test_check_double_inequalities.py` is a pytest suite over
the flagged forms (every relation spelling, both directions, and a clause inside a macro argument),
the unflagged ones (interval membership, a longer chain, a chain with `=`, opposite directions, a clause split at a separator, and an empty operand),
the skips, the diff scoping with moved lines,
the blocking default of `main()`, its warn mode, and the defaults that the script, `action.yml`, and the reusable workflow must agree on.
The allow comment's reason is required, and a test pins that.
CI runs it in the `double-inequalities` job in `_selftest-content-checks.yml`, followed by real
`uses: ./check-double-inequalities` calls over a staged page.

`check-r-head/tests/test_check_r_head.py` is a pytest suite over
the printing forms (a call, a pipeline ending in `head`, or a `print()` wrapper),
the non-printing ones (assignments, uses nested in a call or piped on, braces, `.head()`, comments, and strings),
which chunks are read (R info strings, other engines, a longer fence, or an HTML comment),
which are in scope (a `_dat-*` file, a `#dat-` div, or a div nested in one),
the allow comment, whose reason is required,
the diff scoping (a statement counts when any of its lines is added, and moved lines are exempt),
`main()`'s blocking default, its warn mode, and the defaults that the script, `action.yml`, and the reusable workflow must agree on.
Seventeen mutations were confirmed to turn a named case red, each on a copy of the package,
including dropping the reason the allow comment needs, reading `%in%` as a pipe, never closing a div, and testing only the line that holds `head`.
CI runs it in the `r-head` job in `_selftest.yml`, followed by real
`uses: ./check-r-head` calls over a staged data subfile.

`check-language-suffix-names/tests/test_check_language_suffix_names.py` is a pytest suite over
the flagged bindings in each language (assignment targets, tuple targets, annotated targets, augmented assignment, R's right assignment, loop variables, definitions, `as` targets, and walrus targets),
the forms that pass (uses, assignments to elements, assignments to attributes, keyword arguments, strings, comments, and a bare suffix),
which chunks are read (executable `{r}`, `{python}`, and `{julia}` chunks, not a plain fence), which scripts are read,
the allow comment, whose reason is required,
the diff scoping with moved lines, the skip with no base,
`main()`'s blocking default, its warn mode, and the defaults that the script, `action.yml`, and the reusable workflow must agree on.
CI runs it in the `language-suffix-names` job in `_selftest-content-checks.yml`, followed by real
`uses: ./check-language-suffix-names` calls over a staged page.

`check-citation-authors/tests/test_check_citation_authors.py` is a pytest suite over
the flagged forms (`et al.`, a list of authors, a particle, a possessive, an accent, a hyphenated name, and a name on the previous line),
the unflagged ones (`[-@key]`, crossrefs, emails, a name in link text, a name in bold, a name in an earlier sentence, and a name outside the window),
the skips (fences, spans, comments, front matter, and the allow comment, whose reason is required),
`main()`'s exit code with `fail` off (the default) or on, the diff scoping, and the defaults that the script, `action.yml`, and the reusable workflow must agree on.
Five mutations were confirmed to turn a case red:
dropping the `[-@key]` exemption, the term masking, the previous-line carry, the guards that keep `et al.` from ending a sentence, or the sentence cut itself.
CI runs it in the `citation-authors` job in `_selftest.yml`, followed by real
`uses: ./check-citation-authors` calls over a staged page.

`check-swallowed-citations/tests/test_check_swallowed_citations.py` is a pytest suite over
the flagged forms (a citation bracket after a crossref on one line, after one line break, with `[-@key]`, or with `[see @key]`),
the unflagged ones (punctuation, a bracketed crossref, a link, a span, a bracket with no citation, an ordinary citation, a blank line, or an email),
the skips (fences, spans, comments, front matter, and the allow comment, whose reason is required),
the two-line scope (kept when only the crossref line or only the bracket line is added),
`main()`'s exit code with `fail` on (the default) or off, and the defaults that the script, `action.yml`, and the reusable workflow must agree on.
Seven mutations were confirmed to turn a case red, among them dropping the line carry, the crossref-line scope, the link lookahead, and the reason the allow comment needs.
CI runs it in the `swallowed-citations` job in `_selftest-content-checks.yml`, followed by a whole-tree call over this repository and real
`uses: ./check-swallowed-citations` calls over a staged page.

`check-citation-locators/tests/test_check_citation_locators.py` is a pytest suite over
the flagged forms (the lds#3923 cases, "&", `[-@key]`, a prefix, and one citation of several),
the unflagged ones (a braced locator, a list, "and" in a prefix or between citations, a word holding "and", a link, a span, and a bracket spanning a line break),
the locators Pandoc does and does not read whole under `whole-locator`, and that they pass without it,
the web links that `web-parts` warns about and the ones it passes,
the skips (fences, spans, comments, front matter, and the allow comment, whose reason is required),
`main()`'s exit code with `fail` on (the default) or off, the diff scoping, and the defaults that the script, `action.yml`, and the reusable workflow must agree on.
CI runs it in the `citation-locators` job in `_selftest-content-checks.yml`, followed by a whole-tree call over this repository and real
`uses: ./check-citation-locators` calls over a staged page.

`check-chunk-options/tests/test_check_chunk_options.py` is a pytest suite over
the dropped options (the lds#2920 chunk, and an option after code, a blank line, or a comment, in seven engines),
the chunks read in full and the fences that are not chunks, the allow comment, whose reason is required,
the scope (a comment added over an old option counts, and an untouched chunk does not),
`main()`'s exit code with `fail` on (the default) or off, and the defaults that the script, `action.yml`, and the reusable workflow must agree on.
CI runs it in the `chunk-options` job in `_selftest-content-checks.yml`, followed by real
`uses: ./check-chunk-options` calls over a staged page.

`check-ojs-blocks/tests/test_check_ojs_blocks.py` is a pytest suite over
the silent blocks (the lds#2467 cell, a `return` that belongs to a nested function, a bare `return`, and the word in a string, a comment, or a regex),
the cells that pass (named, returning, or yielding, and a function or class whose brace is on its own line),
the chunks that are not shown, the allow comment, whose reason is required,
the scope, `main()`'s exit code with `fail` on (the default) or off, and the defaults that the script, `action.yml`, and the reusable workflow must agree on.
CI runs it in the `ojs-blocks` job in `_selftest-content-checks.yml`, followed by real
`uses: ./check-ojs-blocks` calls over a staged page.

`check-list-markers/tests/test_check_list_markers.py` is a pytest suite over
the misread lines (the lds#370 poll, and each marker form in a bullet, a numbered item, an item's second paragraph, and a definition list),
the lines that pass (a lettered list after a blank line, a nested list after a finished sentence, a marker in an ordinary paragraph, and forms Pandoc reads as text),
the skips (fences, comments, front matter, and the allow comment, whose reason is required),
`main()`'s exit code with `fail` on (the default) or off, the diff scoping, and the defaults that the script, `action.yml`, and the reusable workflow must agree on.
CI runs it in the `list-markers` job in `_selftest-content-checks.yml`, followed by real
`uses: ./check-list-markers` calls over a staged page.

`check-nav-sync/tests/test_check_nav_sync.py` is a pytest suite over
each difference the check reports, nested sections, several sidebars, the `ignore` input,
the choice of config file, and a file it cannot read.
CI runs it in the `nav-sync` job in `_selftest-content-checks.yml`, followed by real
`uses: ./check-nav-sync` calls over a staged site.

`check-errata-label/tests/test_check_errata_label.py` is a pytest suite over
each combination of label and `Errata:` line, what does not count as an edit,
the inputs, and the runs it skips, in throwaway git repositories.
CI runs it in the `errata-label` job in `_selftest-content-checks.yml`, followed by real
`uses: ./check-errata-label` calls over an uncommitted edit.

`check-example-placement/tests/test_check_example_placement.py` is a pytest suite over
each rule (each kind of div, a run of definitions, an exercise in place of an example, and each way to link a definition),
the supporting content that may sit between a definition and its example and the content that may not,
nested divs, code blocks, the line reported in an included subfile,
the allow comment, whose reason is required,
and throwaway git repositories for the scope:
a new example that follows an exercise, a commented-out include that strands an example, the changes that do not strand one, a removed example, a renamed page, and the skip with no base.
CI runs it in the `example-placement` job in `_selftest-content-checks.yml`, followed by real
`uses: ./check-example-placement` calls over a staged page.

`check-table-captions/tests/test_check_table_captions.py` is a pytest suite over
the flagged tables (pipe, grid, indented, quoted, and printed by a chunk),
each way to caption one, the forms that are not tables,
the allow comment, whose reason is required,
the scope, `main()`'s exit code, and the defaults that the script, `action.yml`, and the reusable workflow must agree on.
CI runs it in the `table-captions` job in `_selftest-content-checks.yml`, followed by real
`uses: ./check-table-captions` calls over a staged page.

`check-nested-python-calls/tests/test_check_nested_python_calls.py` is a pytest suite over
the nested forms (by position, by keyword, unpacked, and at each level),
the forms that pass, the fences that are not Python chunks,
the allow comment, whose reason is required, the scope,
`main()`'s exit code with `fail` on (the default) or off, and the defaults that the script, `action.yml`, and the reusable workflow must agree on.
CI runs it in the `nested-python-calls` job in `_selftest-content-checks.yml`, followed by real
`uses: ./check-nested-python-calls` calls over a staged page.

`check-legend-position/tests/test_check_legend_position.py` is a pytest suite over
the flagged places in each library, the places that pass,
the legends left to a default place, which need `implicit`,
the code read (a chunk, a script, but not a plain fence and not a commented-out line),
the allow comment, whose reason is required, the scope,
`main()`'s exit code with `fail` on (the default) or off, and the defaults that the script, `action.yml`, and the reusable workflow must agree on.
CI runs it in the `legend-position` job in `_selftest-content-checks.yml`, followed by real
`uses: ./check-legend-position` calls over a staged page.

`check-simulated-data/tests/test_check_simulated_data.py` is a pytest suite over
each flagged form, each form that passes, the simulation topics, how a div joins its solution,
the allow comment, whose reason is required, long input, the scope,
`main()`'s exit code with `fail` off (the default) or on, the bundle, and the defaults that the script, `action.yml`, and the reusable workflow must agree on.
CI runs it in the `simulated-data` job in `_selftest-content-checks.yml`, followed by real
`uses: ./check-simulated-data` calls over a staged page.

`check-page-figures/tests/test_check_page_figures.py` is a pytest suite over
each form of figure, the near misses, the div count,
the include expansion, the allow comment, whose reason is required,
the scope in throwaway git repos,
`main()`'s exit code with `fail` off (the default) or on, and the defaults that the script, `action.yml`, and the reusable workflow must agree on.
CI runs it in the `page-figures` job in `_selftest-content-checks.yml`, followed by real
`uses: ./check-page-figures` calls over a staged page.

`check-citation-placement/tests/test_check_citation_placement.py` is a pytest suite over
the flagged forms (a bold term, an italic term, a gap of words, a line break, a nested id-less div, `prefixes`, and the shape from each of lads#16 and mcs#242),
the unflagged ones (a citation that ends the sentence, a citation before a colon, a copula in the gap, a cross-reference, a paragraph break, and a div outside `prefixes`),
the skips (fences, display math, headings, front matter, and the allow comment, whose reason is required),
a 4000-word paragraph that must scan in linear time,
`main()`'s exit code with `fail` on (the default) or off, the scope (a finding counts when only the term line is added), and the defaults that the script, `action.yml`, and the reusable workflow must agree on.
CI runs it in the `citation-placement` job in `_selftest-content-checks.yml`, followed by a whole-tree call over this repository and real
`uses: ./check-citation-placement` calls over a staged page.

`check-template-identity/tests/test_check_template_identity.py` is a pytest suite over
the derived needles, the flagged lines (either URL, any case, or a listed literal),
the unflagged ones (another repository, a longer name, and the allow comment, whose reason is required),
and `main()` in throwaway git repos: its blocking default, its warn mode, the skip in the template,
the error when no file matches, and the defaults that the script, `action.yml`, and the reusable workflow must agree on.
CI runs it in the `template-identity` job in `_selftest.yml`, followed by real
`uses: ./check-template-identity` calls over a staged config file.

`check-generated-files/tests/test_check_generated_files.py` is a pytest suite over throwaway git repos:
a fresh tree, a data edit with no rerun, a hand-edited output, a new untracked output, a deleted output,
ignored output, `paths`, the warn mode, the fail-closed flag, the three exit-2 cases,
and the defaults that the script, `action.yml`, and the reusable workflow must agree on.
CI runs it in the `generated-files` job in `_selftest.yml`, followed by real
`uses: ./check-generated-files` calls over a staged generator.

`check-lone-subfloats/tests/test_check_lone_subfloats.py` is a pytest suite over
each of the three findings for figures and tables,
the clean forms that sit next to them (such as a tabset inside each subfigure),
what is not a subfloat, the allow comment with its required reason,
diff scoping in throwaway git repos, the skip,
and the defaults that the script, `action.yml`, and the reusable workflow must agree on.
CI runs it in the `lone-subfloats` job in `_selftest.yml`, followed by real
`uses: ./check-lone-subfloats` calls over a staged page.

`check-bitmap-figures/tests/test_check_bitmap_figures.py` is a pytest suite over
each of the three findings (a new bitmap file, a reference, and a raster device),
and over the clean forms beside them (an SVG, a reference in a fence, comment, or code span,
a Markdown image in a script, a renamed bitmap, and a moved line).
It also covers the allow comment with its required reason.
It covers `paths-ignore` over both files and image targets.
It covers diff scoping in throwaway git repos, the skip,
and the defaults that the script, `action.yml`, and the reusable workflow must agree on.
CI runs it in the `bitmap-figures` job in `_selftest-content-checks.yml`, followed by real
`uses: ./check-bitmap-figures` calls over a staged image and page.

`check-equation-labels/tests/test_check_equation_labels.py` is a pytest suite over
labeled versus unlabeled equations, on one line or several lines,
what does not count (fences, code spans, comments, an escaped dollar, inline math),
the blank-line guard against a stray `$$`, adjacent inline math, a removed label, the allow comment with its required reason,
diff scoping in throwaway git repos, the skip,
and the defaults that the script, `action.yml`, and the reusable workflow must agree on.
CI runs it in the `equation-labels` job in `_selftest-content-checks.yml`,
followed by a whole-tree call over this repository and real
`uses: ./check-equation-labels` calls over a staged page.

`check-figure-alt-text/tests/test_check_figure_alt_text.py` is a pytest suite over
the three findings (an image with empty alt text, an `<img>` with no `alt`, and a figure chunk with no `fig-alt`),
the clean forms beside them (alt text, a `fig-alt` attribute, `alt=""`, a chunk with `fig-alt` in either spelling),
chunk options read from `#|`, `%%|`, and `//|` lines and from the chunk header,
what is not read (non-executable fences, code spans, and comments),
the allow comment with its required reason,
diff scoping in throwaway git repos, the skip, the whole-tree mode, `paths-ignore`,
`main()`'s exit codes, and the defaults that the script, `action.yml`, and the reusable workflow must agree on.
CI runs it in the `figure-alt-text` job in `_selftest-content-checks.yml`,
followed by a whole-tree call over this repository and real
`uses: ./check-figure-alt-text` calls over a staged page.

`check-figure-keys/tests/test_check_figure_keys.py` is a pytest suite over
the motivating csci201 diagram (dashed arrows under a caption that keys only bold),
each encoding (dashed links, thick links, `linkStyle`, fills that differ through `style`, `classDef`, `class`, and `:::`, and bold nodes),
the forms that need no key (one style used throughout, an invisible link, text links, arrows inside a label, a `classDef default` on every node),
where a key counts (the `fig-cap`, a `#fig-` div's caption, and up to three lines before the fence, but not across an earlier fence, in a comment, or in `fig-alt`),
which fences are read (`{mermaid}` and plain `mermaid` flowcharts, a `file:` diagram, not a `sequenceDiagram`),
the allow comment with its required reason,
diff scoping in throwaway git repos, the skip, the whole-tree mode, `paths-ignore`,
`main()`'s exit codes, and the defaults that the script, `action.yml`, and the reusable workflow must agree on.
Six mutations were confirmed to turn it red:
requiring one value instead of two, accepting an allow comment with no reason,
dropping the window of lines before the fence, reading every link as solid,
ignoring `fig-cap`, and letting the window cross an earlier fence.
CI runs it in the `figure-keys` job in `_selftest-content-checks.yml`,
followed by a whole-tree call over this repository and real
`uses: ./check-figure-keys` calls over a staged page.

`check-submodule-includes/tests/test_check_submodule_includes.py` is a pytest suite over
path resolution (root, relative, from a parent directory, and escaping the repository),
the flagged forms (a relative path, a quoted path, a nested include, a shortcode in a fence),
the clean ones (the repository's own subfile, an allowed submodule, a name that only starts like a submodule, an escaped shortcode),
the allow comment with its required reason,
diff scoping in throwaway git repos with a `.gitmodules` file, the skip,
and the defaults that the script, `action.yml`, and the reusable workflow must agree on.
CI runs it in the `submodule-includes` job in `_selftest-content-checks.yml`,
which writes a `.gitmodules` naming a submodule, since this repository has none,
then makes real `uses: ./check-submodule-includes` calls over this repository and a staged page.

`check-orphaned-submodules/tests/test_check_orphaned_submodules.py` is a pytest suite over
throwaway git repositories whose submodules are recorded with `git update-index --cacheinfo`, so nothing is cloned.
CI runs it in the `orphaned-submodules` job in `_selftest.yml`,
which then makes real `uses: ./check-orphaned-submodules` calls before and after recording an orphan.

`check-csv-width/tests/test_check_csv_width.py` is a pytest suite over
rows of the wrong width, quoted commas, line ends inside a field, blank rows, an unclosed quote, a byte order mark,
the scope in throwaway git repos, and the defaults that the script, `action.yml`, and the reusable workflow must agree on.
CI runs it in the `csv-width` job in `_selftest-content-checks.yml`, followed by real
`uses: ./check-csv-width` calls over a staged file.

`check-sources-record/tests/test_check_sources_record.py` is a pytest suite over
what a new page is (an added file matching `pages`, not a subfile, not a rename, not split off from existing pages),
what does not make a split (copied text, shared code, shared slide breaks, a line reused, a renamed page's text),
what covers it (a path in a `;`-separated `covers` field, with or without a leading `./`),
the record's validation (the header, the field count, each row's `kind`, each row's `outcome`, and a `none found` row),
when the record is validated in diff mode,
which rows need a license notice and where a notice counts (the page, a nested include, across case and line breaks),
the allow comment with its required reason,
diff scoping in throwaway git repos, the skip,
and the defaults that the script, `action.yml`, and the reusable workflow must agree on.
CI runs it in the `sources-record` job in `_selftest-content-checks.yml`,
followed by real `uses: ./check-sources-record` calls over a staged page and record.

`check-write-idiom/tests/test_check_write_idiom.py` is a pytest suite over
the flagged forms (list markers, labels, the three phrases), the unflagged ones
(notation, `Write down`, mid-line use), the skips (fences, spans, comments, front
matter, the `allow` comment), the diff scoping with moved lines, `main()`'s warn
and fail modes, and the defaults the script, `action.yml` and the reusable
workflow must agree on.
CI runs it in the `write-idiom` job in `_selftest.yml`, followed by real
`uses: ./check-write-idiom` calls over a staged page.

`.github/workflows/scripts/tests/run-assemble-news-tests.sh` is a shell suite
over `assemble-news.sh`, covering the heading map, category validation, and
bullet-marker normalization.
CI runs it as the `assemble-news` job in `_selftest.yml`.

**A repeat assembly merges into the development block's existing sections
(gha#810), and Test 29 pins the data-loss direction, not only the tidy
one.**
Before it, every assembly prepended a fresh set of category headings under
the top-level heading, so the second monthly run left two `## Bug fixes`
siblings under one H1 (ucdavis/bcs#862, failed by the consumer's MD024 gate)
plus an MD012 double blank at the seam.
The script now pre-scans the FIRST top-level section only, splices new
bullets under a heading already present there ahead of its existing ones,
and emits only the absent headings as a fresh block; an older release block
carrying the same heading is not a target (Test 28 diffs it before and
after).
The seam is handled by a `need_blank` state flag in the awk rather than by
reading the next record with `getline`: a record read that way never reaches
the rules below it, so the first draft silently dropped the bullets of a
heading sitting directly under the H1 while still deleting their fragments.
Test 29 is that shape, and the assertion is that the bullet exists.
The heading-to-bullets map crosses into the awk as pairs of lines rather
than delimited records, because the map constrains a heading only to one
line and a tab-separated manifest lost a tab-bearing heading's fragment the
same silent way (Test 30, from the review); "blank" means whitespace-only at
both seams, as markdownlint reads it (Test 31); an empty fragment adds no
stray blank (Test 32); a merged section stays one tight list, the held-back
blank being dropped before a bullet and printed before anything else (Test
27's adjacency assertion); a whitespace-only line after the target heading
is one blank (Test 33); a column-0 `#` followed by a space inside a fenced
code block is not a heading in either pass (Test 34); a fence line arriving
at a splice seam still drains the pending blank, since the fence
short-circuit runs after the seam rules (Test 35); and a tight heading
followed directly by a fence or paragraph gets a synthesized blank between
the new bullets and that content (Test 36).
Test 27 also diffs the older release block before and after, which is the
only assertion that sees the awk-side `in_first` guard and the `delete`
after a merge together.
One `trap ... EXIT`, installed right after `mktemp -d`, removes every temp
path on every exit.

**Its bullet-style cases are where the subtle failures live, and they fail
silently in one direction.**
`resolve_bullet_style()` picks the marker markdownlint's MD004 will hold the
whole assembled file to, so a wrong answer flips that requirement for every
bullet already in the file rather than erroring.
The candidate scan matches "a marker followed by a space", which is also what
a spaced CommonMark thematic break looks like, so the suite's job is to pin
the boundary between the two.
Tests 15 and 18 pin the break cases (`- - -`, `* * *`), and 16, 17, 19, and 20
pin the list cases that merely resemble one: an empty list item (a `*` and
the space after it), a spaced run of `+` (never a break character), two
markers, and a run mixing marker characters.
Test 16's empty item must use `*` rather than `-`: the no-bullet-found
fallback is itself `-`, so a `-` empty item makes the buggy and fixed answers
coincide and the regression goes undetected.

**Prose about this check trips `lint-markdown`, because the construct it
describes is the construct MD038 forbids.**
A bullet marker followed by a trailing space cannot be written inside a code
span: `MD038/no-space-in-code` rejects it, so the sentence explaining the rule
fails the linter the rule is about.
It bit twice on gha#742 -- once in a changelog fragment, caught by CI, and
again in this very section, caught locally.
The fix is to render the example so it cannot match, naming the marker in a
span and the space in prose, rather than rewording around the meaning or
reaching for an inline lint exemption.
This is the self-implicating-example problem
[`Morrison-Lab/ai-config`'s `examples-are-scanned.md`](https://github.com/Morrison-Lab/ai-config/blob/main/shared/writing/examples-are-scanned.md)
describes, in the one shape this repo's own docs keep meeting it.
Run it over a Markdown file you just wrote, rather than waiting for the job --
and pin the version to the one `lint-markdown/package.json` declares, rather
than letting `npx` resolve whatever is current, since an unpinned run is a
different tool from the one CI runs:

```bash
ver=$(node -p "require('./lint-markdown/package.json').dependencies['markdownlint-cli2']")
npx "markdownlint-cli2@$ver" --config lint-markdown/.markdownlint.default.jsonc '*.md'
```

Deriving the version rather than writing it here keeps one declaration, per the
gha#303 precedent.
The difference is observable rather than theoretical: measured on gha#744, an
unpinned invocation reported `0 issues in 0 files` where the pinned 0.23.0
reported `0 error(s)` -- the same verdict through a different output contract,
and a rule-behaviour difference would be exactly as quiet.

**Pin which script a pre/post-fix measurement actually loaded, because the
obvious baseline is wrong exactly when the fix is already committed.**
`git show HEAD~1:<path>` reads the *previous commit*, not the pre-fix state,
so the moment a second commit lands on the branch that baseline silently
contains the fix.
The measurement then reports the fixed behaviour under both labels, which
looks like "the fix changes nothing" rather than like a loading error.
Measured on gha#742: an MD004 comparison read identical numbers for both arms
until a `grep -c` sanity assertion on the loaded script showed the baseline
was the fixed one.
Diff against `origin/<default-branch>` for a pre-fix baseline, and assert the
distinguishing symbol is absent from it before trusting any number.
Five mutations were confirmed to turn a named case red rather than assumed to
-- relaxing the length gate to two, accepting a run mixing `-` and `*`,
ignoring the marker argument to hardcode `-`, treating `+` as a break
character, and dropping the length check that separates an empty item from a
break.

**A fixture that discriminates the code path can still demonstrate none of
the harm, and Test 16's first draft did exactly that.**
It placed a later `* Existing bullet.` beside the empty item, which made
the file MD004-inconsistent *before* assembly -- so the error count was 1
under both the pre-fix and post-fix answers, while the test's own comment
claimed it showed an MD004 flip.
The fixture now carries the empty item as its only bullet, measured at 0
errors unassembled, 1 pre-fix, and 0 post-fix.
Read that as the general shape: when a test's stated rationale is about a
downstream tool's verdict, measure that verdict under both answers rather
than asserting the resolution alone (gha#741 review).

`check-merge-drops/tests/test_check_merge_drops.py` is a pytest suite that
builds one conflicting merge per case in `tmp_path` and resolves it a
different way (gha#958): keeping one side of the whole file is reported, a
hunk-by-hunk resolution is not, and neither is the dropped paragraph moved to
another file, rewrapped, or reworded (unless `similarity` is `1`).
It also pins the `++`-prefixed-content diff-header case, the skip on an empty,
all-zero or unknown base, `fail` through both the flag and
`MERGE_DROPS_FAIL`, and that `action.yml` and the reusable workflow declare
the script's defaults.
Run it with `python3 -m pytest check-merge-drops/tests/ -q`; CI runs it as the
`merge-drops-tests` job in `_selftest.yml`, beside a `merge-drops` job that
runs the real composite over the PR's own merges and then over a one-sided
merge fixture it commits on top of the checkout, asserting `fail: 'true'`
blocks it and `paths-ignore` exempts it.
Five mutations turn a named case red: dropping the whole-tree search,
disabling the rewording test, reporting nothing, treating every `+++` line as
a header, and ignoring `fail`.
Checking the same file by line set instead of by flattened text survives, and
that is the whole-tree search (which also flattens) still holding, not a gap.

**A line the kept side removed in its own history is not a drop.**
A stacked branch merging main after the PR below it was squash-merged already
held that PR's lines, so a rewrite of one on the upper branch reads as main's
line being dropped (Morrison-Lab/lds#3828).
The check exempts a line that some commit in `base..<other parent>` held at
that path and the other parent's tip no longer does.
It does not exempt a near-twin from the other parent: two branches appending
different paragraphs at one place are near-twins too, and
`test_near_twin_does_not_mask_dropped_line_from_other_branch` pins that.
`test_line_the_kept_side_never_had_is_still_reported` is the control.

**The whole-tree search makes this check's fixtures self-implicating.**
A dropped line whose text is quoted anywhere in the merge's tree counts as
moved there, and a selftest fixture's text is quoted in `_selftest.yml`
itself, so the first draft of the `merge-drops` job reported nothing.
The fixture now puts a commit SHA into the dropped line, so its text exists
only in the fixture.
The same holds for a consumer: a changelog or review note that quotes a
dropped line hides that drop.

`lint-markdown/check_list_item_splices.mjs` (tested by
`node lint-markdown/tests/test_list_item_splices.mjs`) flags list-item merge
splices: a list item spliced directly onto preceding paragraph text
with no intervening blank line (gha#324, gha#895).
CI runs it as part of the `lint-markdown` composite action and job in
`_selftest.yml`.

The condition flags a list item whose immediately-preceding line is non-blank
and belongs to a paragraph rather than an existing list item or block structure (gha#324).
To avoid false positives on ordinary wrapped lists (gha#895), the check walks back
from the preceding line to identify whether it belongs to a preceding list item:
tight wrapped continuations and indented paragraphs of loose list items are recognized,
so the subsequent list item is admitted without requiring an artificial intervening blank line.
Thematic break detection requires matching characters and admits spaced delimiters
(such as `* * *` and `- - -`) per CommonMark.
The check is diff-scoped via `LIST_ITEM_SPLICE_BASE_REF` on PRs (set to `all`
for a full scan, or skipped with a warning when empty).
Negative controls in `test_list_item_splices.mjs` verify that ordinary wrapped lists
(with or without blank lines, and loose multi-paragraph items), fenced code blocks
(` ``` `, `~~~`), table rows, headings, blockquotes, and thematic breaks (compact or spaced)
pass cleanly without triggering splice errors.

`lint-markdown/check_table_splits.mjs` (tested by
`node lint-markdown/tests/test_table_splits.mjs`) flags split GFM tables
(gha#558).
A GFM table whose body rows are split across a blank line without repeating the
delimiter row (`|---|---|`) or a table with a blank line between the header row
and delimiter row loses its tabular rendering in GitHub Flavored Markdown.
The check detects orphaned table rows and split table headers across tracked
Markdown files, with negative controls asserting that standalone tables with
delimiter rows, single pipes in prose/code spans, and fenced code blocks pass
cleanly.

`lint-markdown/tests/test_pathspec.mjs` tests `lint-markdown/_pathspec.mjs`
(and its shared pattern mirrored across `lint-qmd` and `lint-yaml`), asserting
correct ignore compilation, list splitting, and cross-platform path matching
for both POSIX and Windows backslash paths.

`.github/workflows/scripts/tests/run-check-diff-scoped-tests.sh` covers
`check-diff-scoped.sh`, the contributor-facing wrapper that runs this repo's
diff-scoped checks over committed content (gha#740).
CI runs it as the `diff-scoped-guard` job in `_selftest.yml`.

**It exists because three checks here share one silent failure, and the
warning prose about it was not enough.**
`check-new-line-breaks`, `check-phi` and `check-typos` all read the commit
graph, so none of them sees a staged or untracked file -- and each then prints
no findings over content it never examined.
The gha#544 paragraph earlier in this section -- "Running that check locally
before a push proves nothing about files you have not committed yet" --
records that trap and its measured recurrence.
The recurrence *after* that paragraph was written is what argued for a
mechanical guard over a third restatement.

**A second silent path turned up while building it, which the issue did not
anticipate: the three checks disagree about an empty base ref.**
`check-new-line-breaks` and `check-typos` skip entirely, while `check-phi`
scans the whole tree.
So a misspelled ref does not error anywhere -- it produces a different wrong
answer per check.
The wrapper refuses rather than passing one through.

**"Could not run" is a third outcome, and collapsing it either way is the same
bug.**
`check-typos` needs an installed binary, so calling its absence a failure
cries wolf and calling it a pass is the exact lie the wrapper exists to
prevent.
It gets exit status 3, distinct from 0 (all runnable checks clean), 1 (a
finding) and 2 (refused).
A real finding outranks an incomplete run, since the finding is actionable
now.

26 assertions across 16 cases.
Nine mutations are confirmed to turn a named case red: dropping the dirty
guard, narrowing the status scan to `--untracked-files=no`, dropping the
merge-base gate, letting the tool-unavailable arm read as clean, letting the
script-absent arm read as clean, letting an incomplete run outrank a finding,
no longer honouring `.gitignore`, dropping the no-base-ref block, and probing
the typos check for its binary without its interpreter.
One deliberately survives, and it is information rather than a gap: removing
the base-ref *resolvability* check changes no verdict, since `git merge-base`
also rejects a nonexistent ref, so that check earns its place by naming the
problem rather than by catching it -- which a message assertion pins instead.

**The "examined nothing" heuristic is guarded twice, so no SINGLE mutation of
it turns a case red, and reporting either gate as confirmed would be false.**
Removing the status gate leaves the anchored pattern, which a violation line
(printed as `::error`) cannot match.
Removing the anchor leaves the status gate, which a finding's non-zero exit
already fails.
Case 12 is killed by removing both together, which is the defect as it
actually shipped.
Read a survivor here as "the other gate still holds", not as missing
coverage -- and note that this is the opposite reading from the mis-aimed
mutations recorded above, so the two are told apart by whether a second
mechanism covers the same outcome.

The `.gitignore` case is the one keep-if-trimmed assertion pointing the
opposite way from the rest: refusing on ignored build output would make the
wrapper unusable, and an unusable guard gets bypassed, which is worse than no
guard.

**A fix for a review finding is the likeliest place for the next one, and
gha#745 produced two in a row.**
Closing B1 -- the guard blessing a check that examined nothing -- meant adding
a read of each check's own "Skipping" admission.
That read scanned the check's whole output before testing its exit status, and
these checks print up to 77 characters of the offending line, so a genuine
violation whose text quoted the phrase was reclassified as "examined nothing"
and downgraded from a blocking exit 1 to a non-blocking 3.
The fix for the unearned-clean-verdict defect produced an unearned clean
verdict.
Closing that in turn introduced a `set -e` regression, since `out=$(cmd)` is a
simple assignment and a failing check terminated the script there.

Two things make this worth a rule rather than an anecdote.
A fix is written under the belief that its region is now the best-understood
part of the diff, which is exactly the belief that stops it being re-read
adversarially.
And it arrives late, when the reviewer has already approved everything around
it, so it gets the least scrutiny of anything in the change.

- **Do:** re-run the full mutation sweep after a fix, not only the case the
  finding named.

- **Do:** ask what NEW failure the fix's own mechanism can produce, in the
  same terms as the finding it closes.

- **Don't:** treat a fix as smaller than the code it replaces -- both of
  these were a few lines.

**The self-implicating-example hazard has a RUNTIME form, not just a
lint-time one.**
The two references above are about a checker scanning a file, where the
remedy is to render the example so it cannot match.
Here a *running* guard matched on `scanning the whole tree instead`, and on
`Skipping the` plus the space after it -- strings this repo's own prose
quotes, in that script's header and in this file.
Writing this very paragraph tripped MD038 on that trailing space, which is
the lint-time form biting inside the entry about the runtime form.
So a PR editing the documentation could downgrade its own findings, and the
mechanism is the corpus describing its own detector's vocabulary.
The remedy is the same shape but applies to matching rather than to writing:
anchor on the emitting form (`^::warning::`), and gate on a signal the prose
cannot forge -- here the exit status.

- **Do:** ask, of any heuristic keyed on a string, whether this corpus
  documents that string.

- **Don't:** rely on a free-text match when the text is something the repo
  writes about.

**An earlier revision of this paragraph claimed six mutations were confirmed
when one of them was not**, and the gap is worth keeping rather than quietly
correcting.
The tool-unavailable arm and the script-absent arm both end in "this check did
not run", so mutating the second felt like covering both; it does not, and the
suite stayed fully green while the wrapper returned 0 over a check that never
ran.
That is this file's own mis-aimed-mutation lesson, committed against the
paragraph that states it (gha#745 review).

**The harness absolutizes `SCRIPT` deliberately.**
Every case `cd`s into a throwaway fixture repo before invoking the script, so
a relative override resolves against the fixture instead and fails every case
at once -- which reads as a broken implementation rather than as a harness
pointed at nothing.
Measured while landing gha#740 against an implementation that was fine.
An earlier revision of this paragraph put a specific count on that
measurement and explained it by saying the cases refusing before invoking the
script still passed; no case does that, so the explanation was invented and
the count was stale (gha#745 review).

`.githooks/pre-push` runs the wrapper before a push, and **nothing installs
it**: git only honours it once a contributor opts in with
`git config core.hooksPath .githooks`.
That is deliberate, since whether this repo wants committed hooks at all is a
policy question rather than a technical one.
The hook warns and pushes on exit 3 rather than blocking, because a hook that
blocks on the contributor's toolchain rather than on their code gets disabled,
and then guards nothing.

`check-secrets/tests/test-build-config.sh` is a shell suite over
`build-gitleaks-config.sh`, the script that turns the `paths-ignore`,
`allowlist-file`, and `config` inputs into the gitleaks TOML the scan runs
under.
That generator is the piece worth testing because its failure mode is
one-directional: a bug there widens an allowlist and quietly suppresses real
findings, so the check goes green rather than breaking.
Run it with `bash check-secrets/tests/test-build-config.sh`; CI runs it as the
`secrets-tests` job in `_selftest.yml`, alongside a `secrets` job that
exercises the real composite against this repo's own full history -- the same
"local composite, not yet the `@v2`-pinned reusable-workflow chain" precedent
`phi` and `new-line-breaks` use above.

Two of its cases are the ones to keep if the suite is ever trimmed.
A pattern carrying `'''` is refused rather than written, since a TOML literal
string has no escapes and one would truncate the array, changing which
findings are suppressed; that case was confirmed to fail when the guard is
stubbed out.
And a named-but-missing `config`/`allowlist-file` is an error rather than a
silent fall back to the default ruleset -- a typo'd path must not read as "no
allowlist".

`check-secrets/tests/test-generated-config.sh` runs the real gitleaks under
the generated config, as a step of the `secrets` job, since the text of the TOML
does not show what gitleaks makes of it: an allowlist's `paths` and `regexes`
are alternatives unless the table sets `condition = "AND"` (gha#2116).

`check-secrets/tests/test-scan-secrets.sh` covers the other half, and exists
because the `secrets` job structurally cannot.
That job runs against this repo's own history, which is clean by design and by
measurement, so it always takes the zero-findings early return -- meaning the
`fail`-keyed branches, the annotation loop, the step summary, and the exit code
never execute in CI.
Round 1 of gha#385's review found a fail-open `fail` bug in exactly that region
while both selftest jobs stayed green, which is the same shape as the
`check-new-line-breaks` lesson two paragraphs up: a step that cannot fail
proves nothing about the code past the point it returns.

The fix is a **stub `gitleaks`** on `GITLEAKS_BIN_DIR` that writes a canned
report and exits 0, so the real branching runs offline with no download and no
network.
Reintroducing either of the two bugs those tests were written for -- the
fail-open comparison, or truncating the fingerprint to a 12-character SHA --
turns two assertions red each; both were confirmed by mutation rather than
assumed.

**Its fixtures carry no credential-shaped strings, deliberately.** The
`secrets` job scans this repo's own history, so a realistic dummy token in a
committed fixture would trip it forever after -- the committed-fixture trap
the paragraph below describes, in the one form no runtime generation can
undo, since the commit that added it stays in history.
The canned report the stub writes carries only `RuleID`, `File`, `StartLine`,
`Commit`, and `Fingerprint`, never `Match` or `Secret`, for the same reason.

`check-junk-files/tests/test-check-junk-files.sh` is a shell suite driving
`check-junk-files.sh` against throwaway git repos built in `$TMPDIR` -- nothing
committed, for the same reason the `test-coverage` fixture is generated: a
committed `.DS_Store` would be swept into this repo's own `junk-files` selftest
job forever after.
Every fixture is force-added (`git add -Af`), because a developer running the
suite on a vaccinated machine has a global gitignore that silently skips the
very files under test.
CI runs it as the `junk-files-tests` job in `_selftest.yml`, alongside a
`junk-files` job that exercises the real composite: once against this repo's
clean tree, once against a `.DS_Store` staged into the index (the scan reads
the index, so no commit is needed) with `continue-on-error` plus an `outcome`
assertion, and once with that file exempted through `paths-ignore` -- the two
input paths a wiring typo would silently turn into "checks nothing" and
"exempts nothing".
The four cases to keep if the suite is ever trimmed are the negative ones,
because each pins a decision that is silent when reversed: a force-added file
listed in the repo's own `.gitignore` is not reported (passing
`--exclude-standard` reports it), `paths-ignore: 'vendor/'` really exempts the
directory (implementing it as gitignore `!` lines exempts nothing), an empty
pattern set is an error rather than a green check that examined nothing, and a
filename merely *containing* `.DS_Store` is not a match.
All five mutations were confirmed to turn the suite red rather than assumed
to, the sixth being the defaults-agreement check that `action.yml` and
`.github/workflows/check-junk-files.yml` declare the same `patterns` string --
the gha#303 precedent, and here a drift would hand a consumer of the reusable
workflow a different pattern set from a consumer of the composite with nothing
red.

`check-typos/tests/test_check_typos.py` is a pytest suite driving
`check-typos.py` against throwaway git repos and a stub `typos` binary that
writes canned JSONL -- no download, the same remedy check-secrets records
for its scan script.
The cases to keep if the suite is ever trimmed are the negative ones:
empty / unresolvable `base-ref` skips rather than scanning the whole tree
(a whole-tree fallback would reflag every known misspelling the corpus
already carries), a pre-existing typo on an untouched line is not
flagged, a filename typo on a content-only edit of an already-named
file is not flagged (the finding is produced and then dropped, not
skipped), a rename into a misspelled name is flagged, `fail: yes`
still blocks, a named-but-missing config is an error rather than a
silent fall back to defaults, a stub
exit other than 0 or 2 is a tool error even when `fail` is false, an
added line starting `++` plus a space is not parsed as a diff file
header, and a checksum mismatch refuses to install the binary.
CI runs it as the `typos-tests` job in `_selftest.yml`, alongside a
`typos` job that exercises the real composite (real installer, real
`typos` 1.52.2): a no-`base-ref` call against this repo's own tree (which
carried a handful of pre-existing hits as of 2026-08-26, so a broken skip
would fail it), a fixture whose only typo is pre-existing (diff-scoped
pass, `base-ref: all` fail), and a newly-added `.qmd` typo that
`spellcheck.yml` cannot see, plus that file exempted through
`paths-ignore`.
The fixture checkout is generated at runtime
(`check-typos/tests/make-fixture.sh`).
The misspelling is also used as fixture payload in the pytest sources, so
a later whole-tree dogfood of this repo should `paths-ignore`
`check-typos/tests/`.

`check-quarto-links/tests/` and `check-orphaned-images/tests/` are pytest
suites over throwaway git repositories built in `tmp_path`, never committed,
since a committed dead link or unused image would be swept into this repo's
own dogfood of both checks.
The cases to keep are the negative ones: code blocks (fenced or indented),
code spans and HTML comments are not links while a list item's indented
continuation is, a nested subfile resolves from the top-level page and not
from its own directory, an escaped include
includes nothing, an unresolvable `base-ref` skips rather than widening, and
each way a source names an image counts as a use.
Each also pins its long-line cost, because the first draft of the image
tokenizer used a lazy pattern that went quadratic on an inlined data URI.
CI runs both as the `quarto-links-orphaned-images` job in `_selftest.yml`,
then calls both composites over this repo's own tree and over a staged dead
link and unused image.

**Both checks' staged fixtures were invisible to them at first, each for
the reason the check exists.**
The fixture directory began with `_`, so `check-quarto-links` skipped its
page as one Quarto never renders.
The fixture image's name was written in `_selftest.yml`, which
`check-orphaned-images` reads as a source, so the image counted as used.
The fixture now lives in an unprefixed directory, and the image's name is
built at run time --- the same self-implicating shape the `merge-drops`
fixture records above.
The job's reference page met a third form: Quarto expands a shortcode even
inside a code span, so an example `include` or `meta` shortcode on a page
must be escaped as `{{</* include ... */>}}`, or the site render fails.

`check-code-similarity/tests/test_check_code_similarity.py` is a pytest suite
driving `check_code_similarity.py` against a **stub `java`** that writes a
canned JPlag results CSV --- no 80 MB jar and no JDK, the same remedy
`check-secrets` records for its scan script.
The stub parses `-r` out of its own argv, so the result-path plumbing is
exercised rather than assumed.

`check-one-function-per-file/tests/test_check_one_function_per_file.py` is a pytest
suite testing the top-level function parsers across Python (AST), R (brace/paren depth, backtick names, lambdas),
Shell (parameter expansion protection), JavaScript/TypeScript (generics, block comment stripping with line preservation),
and Julia (multiple dispatch deduplication), along with opt-out header directives and defaults-agreement.
Run it with `python3 -m pytest check-one-function-per-file/tests/ -v`.

`check-duplicate-roxygen/tests/test_check_duplicate_roxygen.py` is a pytest
suite testing roxygen block parsing, function signature extraction, duplicate parameter detection across functions and files, recommendation formulation (`@inheritParams` and `@inheritDotParams`), opt-out directives, and diff-scoping.
Run it with `python3 -m pytest check-duplicate-roxygen/tests/ -v`.

`check-informal-definitions/tests/test_check_informal_definitions.py` is a pytest
suite testing Quarto div stack parsing, bold defining terms, math operators outside def divs, display-math naming sentences, nested section scopes, and diff scoping.
Run it with `python3 -m pytest check-informal-definitions/tests/ -v`.

`check-quarto-prose/tests/test_check_quarto_prose.py` is a pytest suite over
the scanner (called as a module) and the driver (run as a subprocess against
throwaway git repos in `tmp_path`, nothing committed).
The cases to keep if it is trimmed are the negatives, each of which fails
under a named mutation: a phrase inside a four-backtick fence that holds a
three-backtick fence passes while the same phrase after the fence closes is
reported, an `#exm-` div after a closed notes div passes, a longer closing
fence ends an unclosed inner div, an allow comment exempts only the phrase it
names, an empty `base-ref` skips instead of scanning, and a phrase on an
untouched line is not reported while one on an added line is.
Six mutations were confirmed to turn a named case red: closing a fence on any
fence line, matching a closing div fence by innermost-only, disabling the
allow comment, defaulting an empty base-ref to `all`, dropping diff scoping,
and disabling the first-line test.
CI runs it in the `quarto-prose` job in `_selftest.yml`, which then calls the
local composite over a fixture staged into the index: a clean page, a page
with a banned phrase and a page with an example in a notes div (the last two
must fail), then one call per input a wiring typo would silently drop
(`paths-ignore`, `fail`, `idioms-file`, `allow-file`).
Every call names the fixture in `globs`, because this repo's own docs quote
the banned phrases and a whole-tree call would flag them.

`student-qmd/tests/test_student_qmd.py` is a pytest suite driving the writer
and the checker against Quarto projects built in `tmp_path` per case
(gha#922).
Every negative control `Morrison-Lab/mlg#22` ran against its own copy of this
check is one of its cases, and each is a damage to a generated file that the
checker must name: an answer div in three spellings (quoted-brace, bare, and a
`when-profile="solution"` div), a leaked answer (two characters, and a paragraph), a leftover include,
an HTML comment, added metadata, an end-of-line front-matter comment, a
dropped exercise, a `quarto render` chunk, and a missing file.
A source with an answer in a raw HTML `<div class="sol">` must fail the
writer with no student file written, and fail the checker's source-side
check, while a `<div class="note">` control must pass both;
the writer's five `:::` spellings of an answer div are also run through the
checker, so the two cannot disagree about them unnoticed.
The cases that need Quarto skip without it unless
`STUDENT_QMD_REQUIRE_QUARTO=1` is set, as the `student-qmd` selftest job sets
it, so a CI runner that lost Quarto fails instead of passing on the pure
Python cases alone.
That job also runs the real composite twice against a fixture generated at
runtime by `student-qmd/tests/make-fixture.sh`: a clean project whose student
file must be written without its answers and must render alone, and the same
project with its answer in a `.solution` div, which must fail the check
rather than the generator.
The clean project places a different marker file at each path a nested
include could resolve to, and the job renders it with Quarto itself to pin
that the generator picks the one Quarto picks --- the one claim the Pandoc
check cannot audit, since both sides of that check share the include
expansion.

**The refusal cases are the ones to keep if the suite is ever trimmed, and
they all fail in one direction.**
A similarity check that could not run prints no findings, which is
indistinguishable from a check that ran and found none --- so a missing
corpus, an empty corpus, a corpus of loose files rather than submission
directories, a JPlag crash, a missing `results.csv`, an empty one, a missing
column, an unparseable similarity, and a digest mismatch are each an error
rather than a quiet pass.
Two of them are less obvious and were found by review rather than by writing
the script: two roots sharing a directory **name** are ambiguous, because
JPlag labels every submission by that name, and a comparison that ran but
produced no pair involving the submission under review evaluated nothing that
mattered.
A clean run prints how many pairs it examined, which is what makes a real pass
distinguishable from a vacuous one.
Nine mutations were confirmed to turn a named case red rather than assumed to,
including one that is easy to get backwards: a digest mismatch must delete a
jar from **our** cache and must not delete one the caller passed with `--jar`,
which is a file the action does not own.

CI runs it as the `code-similarity` job in `_selftest.yml`, unit tests first,
then three real `uses: ./check-code-similarity` calls against a generated
fixture --- a renamed-identifier copy that must be flagged, an unrelated
corpus that must not be, and an empty-but-present corpus that must error.
All three directions are asserted, because a job running only the first would
pass just as well if the action flagged everything.
The fixture is generated at runtime (`check-code-similarity/tests/make-fixture.sh`),
per the committed-fixture rule above --- a committed R fixture would be swept
into the `bib`, `phi`, and `typos` jobs' own scans.

**JPlag's R grammar does not parse R's native pipe `|>`.**
Measured on gha#296, detection degraded rather than failed: a copy with every
identifier renamed still scored 1.0, an unrelated submission 0.0, and a copy
whose pipe style had been rewritten from `|>` to `%>%` also 1.0.
The parse errors are surfaced as a counted warning rather than swallowed,
because dropped tokens make the reported similarity a lower bound.

`check-extra/tests/test-check-extra.sh` is a shell+R suite over
`check-extra.R`.
The bash half pins that `action.yml` and
`.github/workflows/check-extra.yml` declare the same
`check-readme-freshness` default -- the gha#303 precedent, because a drift
here would hand a consumer of the reusable workflow a different freshness
gate from a consumer of the composite with nothing red.
The R half pins the decisions that are silent when reversed: an unknown
`check` name is an error, a missing `tests/testthat` or `vignettes/`
inside the combined warnings job is a skip rather than a failure, a
missing `README.Rmd` or `tests/testthat` on the dedicated README /
random-order jobs is a failure, a dirty or untracked `README.md` fails
freshness, `parse_flag` is fail-closed, and a `warning()` in a test file
fails the warnings sweep (when pkgload and testthat are installed).
CI runs it as a step in the `check-extra` job in `_selftest.yml`, after
three real `uses: ./check-extra` calls against a generated fixture (one
per check) and before a fourth call against a warning-in-example fixture
that must fail.
The fixture is generated at runtime
(`check-extra/tests/make-fixture.sh`).

`lint-changed-files/tests/test-lint-r-scope.R` is an R suite over
`lint-r-scope.R`: scope validation, PR-file filtering (removed files
dropped; walking 101 files only proves the walker does not drop list
elements), a grep of `lint-changed-files.R` for `.limit = Inf` (that
is the pagination pin -- `pr_changed_paths` never calls `gh::gh`),
dotfile exclusions (an unchanged `.lintr.R` is excluded; `.git/` is not
listed), and -- when lintr is installed from CRAN -- the
`changed-files` exclusion pattern plus the DESCRIPTION vs no-DESCRIPTION
split (`lint_package` vs `lint_dir`), and the `linter-call` input that
overrides it, so a Quarto site with a `DESCRIPTION` can lint its `.qmd` chunks (gha#2534).
Those lintr cases `setwd()` into the fixture and pass GitHub-shaped
repo-relative filenames (`dirty.R`, `pkg/R/bad.R`), because
`rel_to_path()` prefix-matches against `path` and an absolute
`tempfile()` path would make every `changed-files` case return empty
lints before lintr runs.
Run it with `Rscript lint-changed-files/tests/test-lint-r-scope.R`; CI
runs it as the `lint-changed-files-tests` job in `_selftest.yml`,
alongside a `lint-changed-files` job that exercises the real composite
(`uses: ./lint-changed-files`, not `@v2`) against a generated project
fixture with no `DESCRIPTION` -- the setup path `lint-changed-lines`
does not cover.
That composite job uses `scope: project` only: untracked fixtures are
invisible to the PR-files API, so `changed-files` `gh::gh` wiring is
not an end-to-end selftest (the same gap `lint-changed-lines` has).
The two fixtures differ in exactly one thing (`<-` vs `=` under a
`.lintr.R` that enables only `assignment_linter`), so a default-config
change on CRAN cannot turn the clean variant red.
The fixture is generated at runtime
(`lint-changed-files/tests/make-fixture.sh`).

**Generate selftest fixtures at runtime; don't commit them.** A fixture
committed under a composite's `tests/` dir (e.g. a minimal R package for
`test-coverage`) gets swept into OTHER selftest jobs' repo-wide scans: the
`bib` job's dependency resolution tries to treat it as a real package, and the
`phi` job's PHI scanner flags any synthetic identifier in it (a fake
maintainer email, etc.). Generate the fixture in a small script
(`test-coverage/tests/make-fixture.sh` is the pattern) that the `coverage`
selftest job runs before invoking the composite, instead of committing R
package source files (gha#148).

`.github/workflows/scripts/tests/run-r-cmd-check-workflow-tests.py`
parses `r-cmd-check.yml` and `examples/r-cmd-check.yml` and asserts the
contracts that a live `R CMD check` in this repo cannot: `cache: false` on
the hard job, that job gated to `pull_request`, `_R_CHECK_FORCE_SUGGESTS_`
hard-coded false there, no `linux-container` on that job, `error-on`
defaulting to `'"note"'` on the full matrix and forwarded to that
job's `check-r-package` step, the hard job omitting `error-on` so
r-lib's `'"warning"'` default applies, both jobs setting
`_R_CHECK_CRAN_INCOMING_` from `cran-incoming-remote` (r-lib forces
it false when unset), the full job's Quarto skip keyed on `verse`
rather than every ubuntu cell, the issue-required inputs present,
and the example stub's concurrency group keyed on `github.ref`
rather than `github.head_ref` alone.
This repo is not an R package, so `_selftest.yml`
does not run the reusable workflow end-to-end.
A `uses:` job cannot materialize an R-package fixture the called
workflow's own checkout would see.
Run it
with
`python3 .github/workflows/scripts/tests/run-r-cmd-check-workflow-tests.py --self-test`;
CI runs it as the `r-cmd-check-tests` job.
Fifteen mutations are confirmed
to turn it red: flipping `cache: false`, dropping the `pull_request` gate,
restoring upstream's `github.head_ref`-only concurrency group,
forwarding `inputs.error-on` on the hard job, dropping `error-on` from
the full matrix Check step, dropping `_R_CHECK_CRAN_INCOMING_`,
dropping `_R_CHECK_FORCE_SUGGESTS_` from the full job, restoring rpt's
skip-Quarto-on-every-ubuntu condition, a verse-only skip that is
not limited to `ubuntu-latest`, dropping `PKG_INCLUDE_LINKINGTO`,
dropping `julia-actions/cache`, dropping Julia project instantiation,
dropping `apt-get install`, dropping macOS brew install, and breaking the
exact `' gettext '` token match.

`.github/workflows/scripts/tests/run-version-check-workflow-tests.py`
pins `version-check.yml`'s live-label exemption the same way, and for the same
reason: that workflow needs a live `pull_request` event and a labelled PR, so
`_selftest.yml` cannot exercise it end to end.
CI runs it as a step in the `dev-version` job.

**What it pins is the set of changes that are silent when reversed**, which is
the whole hazard here.
Reading the label from `github.event.pull_request.labels` returns the labels
frozen into the triggering event's payload, so a label applied afterwards is
invisible and an approved or re-run job reuses the same stale payload --- the
exemption never fires, and a check that never exempts is indistinguishable
from one whose exemption nobody asked for (gha#722).
So the assertions are: the payload path stays gone, `pull-requests: read` is
granted, the read is paginated, the read is a plain assignment **and** not
inside an `if`/`while` condition (where `set -e` is inert by design), the step
runs under `set -euo pipefail`, both sides are case-folded, no hardcoded label
spelling competes with the configurable input, and the bump-branch bypass
survives.
Nine mutations are confirmed to turn a named case red.

**`pull-requests: read`, not `issues: read`, and the distinction is measured
rather than reasoned.**
GitHub authorizes a label read on an issue object that is a pull request
against the pull-requests permission: `issues: read` alone returned
`403 Resource not accessible by integration` on `check-news`'s first consumer
run (gha#724, fixed in gha#725, which grants both there defensively).
`version-check` already granted `pull-requests: read`, so gha#726 added no
scope at all --- the tracking issue's own prescription of `issues: read`
predates that measurement.

**The suite strips whole-line comments before scanning.**
The passage explaining why the stale-payload path is wrong has to name that
path, so a scan over the raw file flags the comment documenting the rule ---
the self-implicating-example problem
[`Morrison-Lab/ai-config`'s `examples-are-scanned.md`](https://github.com/Morrison-Lab/ai-config/blob/main/shared/writing/examples-are-scanned.md)
describes.
Teaching the checker about comment regions is the fix; rewording the prose so
it cannot say what it means is not.
Whole lines only, so a live read cannot be hidden from the scan by appending a
`#` to its line.

The same `coverage` job exercises the new composite inputs
(`coverage-type`, `comment-donttest`, `comment-dontrun`, `min-coverage`,
`upload-coverage`, `failure-artifact-name`) rather than only the happy
path.
It cannot exercise the reusable workflow's `examples-coverage` input:
that layer calls `Morrison-Lab/gha/test-coverage@v2`, which does not
resolve the new keys until `@v2` slides (the same bootstrapping gap
`dependabot-review` and `failure-issue` record).
The fixture exports `add()` (unit-tested) plus `from_donttest()`
and `from_dontrun()` (covered only by those Rd example wrappers).
A `min-coverage: '100'` call on the default tests type must fail;
otherwise the threshold is a no-op.
A `coverage-type: 'examples,vignettes'` call
with both `comment-donttest`/`comment-dontrun` set false and the same
100% bar must pass.
That is the only combination that actually executes those blocks.
There is no `vignettes/` directory in the fixture:
`type=examples,vignettes` here proves the comma-split and the examples
comment flags, not vignette execution.
The fail-path assertion greps
`${RUNNER_TEMP}/min-coverage-failure.txt` for `below the required`, so a
composite crash that merely reddens `outcome` does not count as pinning
the threshold.
Parser-level cases (empty `min-coverage` disables the
threshold, comma-separated types, invalid values) live in
`test-coverage/tests/test-coverage-helpers.R` and run after the first
composite call, once `setup-r` has put `Rscript` on `PATH`.

`.github/workflows/scripts/check-review-execution.sh` holds
`claude-code-review.yml`'s fail-check guard logic (stub/placeholder-review
detection, quota-exhaustion skip) as a standalone script, so it can run
offline against canned execution-output fixtures instead of requiring a live
Claude API call. `.github/workflows/scripts/tests/run-fixture-tests.sh` feeds
each fixture under `scripts/tests/fixtures/` through the script and asserts
the expected pass/fail/skip/fail-stub outcome (`fail-stub` -- gha#185 -- is a
`fail` fixture that must ALSO write `stub_review=true`, the signature
`claude-code-review.yml` retries on); CI runs it as the `review-fail-check`
job in `_selftest.yml`. These fixtures ARE committed rather than generated at
runtime -- unlike the R-package/PHI-shaped fixtures the rule above warns
about, they're plain JSON execution-output data with no content that would
trip the `bib` or `phi` jobs' repo-wide scans (gha#174).

**Quota exhaustion arrives in two shapes, and the second one has real cost
behind it.**
The original `quota-exhausted.json` is a request rejected at the door --
`total_cost_usd: 0`, `num_turns: 1` with an `error_*` subtype (an `is_error: true`
run with `subtype: "success"` is an execution failure rather than quota exhaustion,
gha#561) -- and the guard keys the graceful skip on that shape.
An account can also run out **mid-review**, which the pair cannot see: gha#520
was observed at 13 turns and $4.10, with `api_error_status: 429` and
`is_error: true` alongside `subtype: "success"`.
Before the fix that fell through to the hard `is_error` exit and reddened
`claude-review` over an account condition the PR's author could not act on,
with no comment on the thread saying so.
Two things constrain any change here.
The detection keys on the structured `api_error_status` field and never on the
`result` message's prose, for the reason `classify-gemini-failure.sh`'s own
header gives (gha#380 finding 1) -- that message is ordinary text, and matching
prose against a transcript is how a genuine failure gets misclassified as a
graceful skip.
And the check sits **after** the gha#391 verdict check rather than beside the
zero-cost one, so a run that stated its verdict and only then hit the limit
still passes; `quota-exhausted-midrun-with-verdict.json` is the fixture that
pins that ordering, and it passes with or without the fix by design -- the
fixture that actually fails when the fix is removed is
`quota-exhausted-midrun.json`, confirmed by mutation rather than assumed.

**A reviewer that redrafts its final message defeats the gha#710 span rule,
and the heading form is what tells the two shapes apart.**
gha#710 widened the posted text to the whole span from the first
verdict-bearing block to the last, because a review split across blocks was
being posted as its tail alone.
gha#805 is that rule's own failure: a reviewer re-ran an instrument between
drafts and produced three complete reviews in a row, each with its own
`### Verdict` heading and structured-review-data block, and the span rule
concatenated all three (Morrison-Lab/ai-config#2966, run 33594599768).
A complete draft carries a verdict *heading*; the gha#710 follow-up tail
writes a line-start `Verdict:` line, never a heading (a mid-sentence "my
verdict stands unchanged" matches neither regex, since both anchor at line
start).
So when more than one block carries an authored heading, the span starts at
the last such block and still runs to the last verdict-bearing block, which
drops the superseded drafts and keeps the tail; one heading leaves gha#710's
behaviour untouched.
**Authored means outside a fence, outside a blockquote, and outside an
indented code block.**
This corpus quotes the literal heading constantly, and a review of this very
script does too, so a later block that only shows the heading shape in a
code fence or blockquotes the previous verdict must not read as a new
draft; with the bare regex it did, and the span then started at the
quotation and dropped the entire real review, which is the failure gha#710
exists to prevent (gha#808 review).
Both the jq detector and the bash invariant skip fenced and blockquoted
lines.
A fence closes only on the same character, at least as long as the opener,
with nothing but whitespace after it (CommonMark, as
`strip-non-invoking-markup.sh` does);
a first draft closed on any fence line, so a backtick fence holding a tilde
line leaked its heading, and a second closed on a run followed by text.
Both accept at most three leading spaces before the `#` or before a fence
run (spaces only: a tab is four columns, so a tab-led backtick line is
indented code rather than a fence), so a line at four columns or a tab is
never a heading, whether indented code or a lazy paragraph continuation;
round 3 of the same review reproduced the drop with indentation, and no
state machine is needed for it.
The awk that counts headings carries no interval expression, per this file's
mawk rule, spells the jq's word boundary as a trailing class, so a plural
"Verdicts" heading counts in neither, and mirrors the jq's one-to-six hash
limit by run length and its space-after-hashes requirement, so
`####### Verdict` and `###Verdict` count in neither.
An unclosed fence runs to the end of its block, so a redraft whose own code
sample is never closed hides its own heading and falls back to the gha#710
span rule; that is malformed input rendered as GitHub renders it, and
ignoring unclosed fences would re-admit the quoted-heading drop.
`verdict-redrafted-thrice.json` pins the rule with a must-contain on the
third draft, a second must-contain on the tail after it, and a
must-not-contain on the first draft;
`verdict-then-quoted-heading.json` pins that a quoted heading is not a
draft, `verdict-then-mismatched-fence.json` that a tilde line does not
close a backtick fence, and `verdict-then-trailing-text-closer.json` that a
run followed by text does not close one either, and
`verdict-then-indented-heading.json` that an indented heading is not a
draft, `verdict-redraft-after-tab-fence.json` that a tab-led backtick line
opens no fence, and `verdict-then-tab-inside-fence.json` that one inside a
real fence closes none (there a tab-admitting extractor un-fences the quoted
heading and drops the real review, the same silent-drop class as the fence
and blockquote cases, and a tab-admitting awk counts two headings in the
correct span, so the one fixture pins both halves);
and `assert_pass` holds every posted review to at most one authored heading,
so a future concatenation fails on whichever fixture produces it.
Nine mutations turn a named case red: disabling the multi-heading branch,
narrowing the span end to the last heading block, dropping the
fence-and-blockquote exclusion, closing a fence on any delimiter, closing
on a run followed by text, widening the heading indent back to any
whitespace, admitting a tab into the fence indentation, lifting the
six-hash limit, and dropping the awk's trailing word-boundary class.
That count is a shape check on our own extraction, not a verdict parse: it
never reads which verdict was stated.

**A later authored `### Verdict` heading is not always a redraft: a reviewer
that wrote a complete review and then appended a short self-correction
carrying its own heading was read by the gha#805/gha#808 last-heading rule as
a redraft, so the review was dropped and only the correction posted, citing
analysis nobody could see (gha#710's failure reintroduced by its own follow-up
fix).**
Measured on UCD-SERG/serocalculator#685, run 34292812731: a 7150-character
review carrying the structured review-data payload, followed by corrections of
1744 and 1520 characters (0.24 and 0.21 of it) carrying none.
Two signals tell them apart.
First, the payload: a complete review emits the `<!-- review-data:` block and
an appended correction does not, so a later heading block without the payload
never replaces a held draft that has it, whatever its length.
That marker is a string this corpus documents, so it is read from the same
fence- and blockquote-stripped text the heading test uses (one `stripped`
definition feeds both) and anchored at line start, since stripped text still
holds inline code spans; a correction that quotes it in a fence or a span
still reads as payload-free, a real payload behind an unclosed fence reads as
absent and falls back to the length signal, and two residuals are stated: a
bare marker quoted at column 0 outside any fence reads as a payload, and so
does a `<!--` at column 0 whose next line begins `review-data:`, since `\s*`
spans the newline (production emits the marker on one line, so that is not its
shape); `classify-review-verdict.sh` is the sibling detector for the marker,
so a widening belongs in both.
The two already differ on two properties, deliberately, and a maintainer
following "widen both" needs to know which: the sibling's marker regex is
unanchored where this one requires `^ {0,3}`, and the sibling additionally
blanks indented lines where this test reaches them through the same anchor.
Second, for every other pair (both with the payload, both without, or a
payload-bearing block after a payload-free draft), length, which matches no
documented vocabulary: a later heading block replaces the held draft only when
it is at least half the length of the longest draft held so far, which starts
as the first heading block and only ever grows; shorter, it is a correction
and the draft it corrects is kept.
The floor is never the previous heading block, so a chain of shrinking blocks,
each at least half the one before, cannot walk the draft below half the
review, and a stray one-line heading ahead of the review cannot lower it.
When a later block does replace the first, the span runs from that draft
through the last verdict-bearing block, corrections included; when none does,
the transcript takes the gha#710 span rule unchanged, from the first
verdict-bearing block.
An empty set of authored headings (the label-form verdict) must not reach the
floor's `$blocks[$hidx[0]]`: a jq error in the span filter previously was swallowed
downstream and posted an empty review under a green check (fixed in gha#861 / gha#871,
which now fails fast with `failure_kind=hard-error`, and which `assert_pass`
refuses by requiring a non-empty posted file).
The residual band is stated rather than hidden: whenever the payload cannot
discriminate the pair -- both blocks carrying it, neither carrying it, or a
payload-bearing block after a payload-free draft -- a correction at least half
the review's length is still read as a redraft.
Carrying the payload does not put a review outside that band, and the
both-carrying case is the one argued below, where the payload is said not to
decide that pair, to be the expected future state.
The measured run sits outside it because its CORRECTIONS emitted no payload,
not because its review did.
The payload is deliberately not used to decide the both-with-payload pair,
which otherwise looks like the obvious place for it: the review prompt tells
every review to close with a verdict heading and append the payload, so a
correction written to the same template carries one too and the marker stops
discriminating exactly there.
`verdict-redraft-with-payload-under-half.json` pins that cell at 0.26, where
both blocks are posted; the verdict is still right there, because the
classifier reads the last payload marker and nothing heading-shaped follows
it.
Both signals err toward keeping.
`verdict-then-appended-correction.json` pins that both the review's analysis
and the last correction are posted, and declares (via `max_verdict_headings`,
a per-fixture ceiling) that its posted text carries three authored headings,
so the gha#805 one-heading invariant still fails on a fourth;
`verdict-redraft-trimmed.json` pins the other side: a trimmed redraft still at
least half its predecessor's length supersedes it.
`verdict-then-long-correction-no-payload.json` pins the payload asymmetry (a
0.66-length correction kept because the review carries the payload and it does
not) with the marker spelled `<!-- REVIEW-DATA:`;
`verdict-then-correction-quoting-payload-marker.json` and
`verdict-then-correction-inline-span-marker.json` pin that a fenced or
inline-span quotation of the marker is not a payload, the former with the real
marker spelled `<!--review-data:`; `verdict-then-correction-near-half.json`
with `verdict-redraft-just-over-half.json` pin the length boundary from both
sides at 0.48 and 0.53 with no payload on either block;
`verdict-shrinking-chain-no-payload.json` with
`verdict-stray-heading-then-shrinking-chain.json` pin the floor: blocks of
0.68 and 0.59 of the one before post the second and third, never the third
alone, with or without a stray heading ahead of them; and
`verdict-label-format.json` is pinned by content, not only by exit code.
`verdict-label-block-before-kept-draft.json` pins the guard that separates the
two span starts: when no later block replaced the first authored heading, the
span falls back to gha#710's own start, the first verdict-bearing block.
Those two coincide in every other fixture, because each one's first
verdict-bearing block is also its first authored heading, so the guard was
unexercised and removing it turned nothing red -- a label-form verdict block
ahead of the review is what separates them.

**Keeping the corrected draft moved the failure downstream rather than
removing it: the posted text can now carry two verdict statements, and
`classify-review-verdict.sh` reads the payload before any prose,
last-MARKER-wins.**
A retracting correction carries no payload of its own, so it lost to the
`CLEAN` payload of the review it retracted, and `require-clean-verdict` went
green over a verdict the reviewer had explicitly withdrawn (gha#857 review,
finding 1).
Reproduced end to end against both scripts, with one transcript: a full review
carrying a `CLEAN` payload, then a short correction with its own `### Verdict`
and `**Needs more work.**`.
`origin/main` posted the correction alone and classified `needs-more-work`;
`e4d2331`, this branch before the classifier fix, posted both and classified
`ready-for-merge`; the branch as it now stands posts both and classifies
`needs-more-work`.
Naming the commit matters, because "the branch" no longer reproduces the
middle row -- that is what the fix changed.
The fix is in the consumer rather than in the span, because the analysis the
correction refers to is exactly what keeping exists to preserve: the
classifier stands its payload fast path down when an authored verdict heading
follows the last payload marker, and the prose scan -- already last-match-wins
over the whole body -- decides instead.
The signal is a heading and never a label form, since gha#710's follow-up tail
is written that way and means the verdict stands, so reading it as a
retraction would invert it; a label-form tail that genuinely contradicts an
earlier payload reaches the posted text through gha#710's own span rule rather
than through this change, and is tracked separately.
It is matched against the payload scan's own candidate text, so a heading that
is fenced, blockquoted or indented cannot fake a retraction.

The general shape is worth keeping separate from the incident.
**When a change widens what a producer emits, the consumer's tie-break rule is
part of the change even though its file is not in the diff.**
Nothing about the span filter was wrong here in isolation, and nothing about
the classifier was wrong before the span could carry two statements.
The defect lived in the pair, so neither file's own tests could see it: the
fixture suite asserts what gets posted and never classifies it, and the
classifier suite had no two-statement input to classify.
Ask what reads the output, and feed it the new shape.

Two of the classifier cases added for it passed for the wrong reason when
first written, both because a LATER gate produced the same answer under the
mutation they existed to catch -- the prose scan strips fences too, so a
wrongly superseded payload fell through to a scan that agreed with it.
Making the prose and the payload DISAGREE is what turned them into real
assertions.
That is this file's own vacuous-negative-assertion rule, met in the suite
written to close a finding about it.
It recurred twice more in one case.
A case turning on a non-ASCII character cannot type that character, since this
repo's sources are ASCII, so it must build one -- and two successive attempts
built nothing: an escape inside an ordinary double-quoted string is left
literal by bash, and so, measured on GNU bash 5.1.16 msys, is `$'\u2014'`.
Both passed, on the BACKSLASH not being a word character.
Explicit UTF-8 bytes work on every build, and `od -c` is what settles it.
The general form: when a case turns on one character, print the bytes the
harness actually produced before believing the case tests anything.

The same rule bit once more, one level up.
The cross-script assertion added for the lesson above
(`expected_verdict` in `run-fixture-tests.sh`, which classifies each fixture's
posted text) caught nothing at first: every correction fixture then in the
suite CONFIRMS the review it follows, so payload and prose agree and the
tie-break is never consulted.
`verdict-then-retracting-correction.json` is the shape that actually broke, and
with it disabling the supersession rule reddens the fixture suite.
The payload matrix had the same hole one cell over:
`verdict-payload-free-draft-then-payload.json` covers a payload-free draft
followed by a payload-bearing block, which both this file and the changelog
asserted was decided by length while no fixture stood behind the claim.
A test that feeds the right consumer the wrong input is still a test of
nothing.
Which fixtures that table must cover is a claim about a SET, so the suite
derives it rather than asserting it in a comment: every fixture declaring a
`max_verdict_headings` ceiling must carry an expectation, bar one documented
exemption, and the run reports counts that partition that population.
The ceiling set is a sound PROXY for "posts more than one verdict statement"
rather than that population itself -- a fixture posting one authored heading
beside a label-form statement carries two and needs no ceiling -- so the check
cannot see that shape.
Exactly two fixtures are of it; the first is in the table by hand as the
compensating control, and the second is left out because its tail confirms
rather than retracts, so it would discriminate nothing.
Each expectation is read off the fixture's own stated verdict lines rather than
off what the scripts currently emit, since recording the latter pins whatever
behaviour exists as the contract -- the first draft of the table guessed one
entry instead and the suite caught the guess.

The supersession rule is a verdict heading PROPER -- the word, then a separator
or the end of the line -- rather than any heading beginning with it, and it
took three attempts to land, each attempt wrong in a different direction.
A `\b`-terminated prefix matched `### Verdict rationale` and
`### Verdict summary`, ordinary sections of a single uncorrected review, so
writing one discarded that review's payload and re-scored it from prose: the
gha#811 failure the fast path exists to prevent.
Requiring the word to END the line then let `### Verdict: Needs more work`
through unsuperseded, and that is not a safe way to be wrong -- for a
retraction, the pre-gha#857 behaviour is the false `CLEAN` the rule exists to
stop.
Allowing leading emphasis made it disagree with `authored_heading`, which
rejects `### **Verdict:**`, so a block the span rule reads as a gha#710 tail --
whose meaning is confirmation -- was read here as a fresh complete one and
reddened an approving review.
The anchor is `^ {0,3}` for the same agreement: `_INDENTED_RE` blanks a tab or
four spaces, and two spaces then a tab is column 4 to CommonMark and to the jq
while satisfying neither.
Then the separator that admits `### Verdict: Needs more work` admitted
`### Verdict-bearing span rule` too, because a dash needs whitespace before it
to be a separator rather than part of a hyphenated word -- and "verdict-bearing"
is vocabulary this repo writes constantly, so a review OF this repo was the
likeliest producer.
Requiring that whitespace then excluded `### Verdict (revised)` and
`### Verdict, revised`, each of which leaves the stale payload deciding.
Five rounds, each closing one direction and opening the other, and the exit was
to stop enumerating what MAY follow the word and state what may not: a heading
whose word continues, into a following word or through a hyphen joined to it,
is a section title, and everything else is a verdict heading with or without a
qualifier.
What settles a dash is whether a word follows it immediately, not whether a
space precedes it: keying on the space read `### Verdict -bearing` as a
separator, so one stray space inverted the answer.

The last of those rounds found the other direction of the same rule: standing
the fast path down must not manufacture a red check.
A CONFIRMING tail in heading form -- `### Verdict` over "Unchanged after a
second read" -- states no polarity the prose scan recognises, so discarding the
payload outright returned `unrecognized` and reddened a review nobody had
retracted.
The payload is held as a floor instead: the prose wins whenever it says
anything, and the held payload answers only when the scan recognises nothing.
That floor then had to be given the primary path's own trust criteria rather
than a weaker set.
It captures whatever the JSON decoder returned, before any type check, so a
scalar payload reached `.get` and killed the run with a traceback, and a
mapping carrying no `schema_version` -- which the primary path refuses outright
-- was trusted here, turning a payload neither contract accepts into an
asserted clean verdict.
A floor under a check is still a check, and it needs the same gate.
The suite had pinned only the LABEL spelling of that sentence, which is the one
shape the rule deliberately ignores, so the accepted shape went untested --
a negative case for the shape a rule skips is not a case for the shape it
takes.
The two detectors still differ past the word, deliberately, since the span rule
only decides which blocks are candidates while this one decides whether a
statement supersedes.

One residual was fixed on gha#862: the scan the fast path falls through to
strips code spans before machine payloads, so an unterminated `<!--` inside
an inline code span does not blank following lines.
Another residual was fixed on gha#863: a label-form verdict tail that genuinely
contradicts an earlier payload stands down the payload fast path so the prose scan
decides, while confirming tails continue to classify from the payload.
A sibling residual remains: the text the supersession check itself searches
is fence-blanked over the whole posted body, where the jq resets fence state
per block, so an unclosed fence between the payload and a later retraction blanks
that retraction's heading.

**A fast path inserted before an existing sanitizer inherits none of that
sanitizer's protections, and classify-review-verdict.sh's own
gha#710/gha#805/gha#808 quoted-verdict guard is exactly what the new path
bypassed.**
gha#845 (Lacaedemon/sparta#1547) reported `verdict=unrecognized` on a
review whose `review-data` payload already carried `"verdict": "CLEAN"`,
unrecognized because the prose was the triage-exemption template ("No
action -- automated, trivial PR that does not need code review").
gha#846's first cut read that payload before the prose scan but from the
raw, unstripped body -- before `strip_machine_payloads` had run -- so a
payload quoted inside a blockquote or a fenced example overrode the live
verdict, the identical quoted-verdict bypass the redraft rule above
already exists to prevent, reintroduced one layer up.
The fix shares one fence/blockquote tracker (`_iter_fence_and_quote_state`,
via `_open_fence`/`_fence_closes`) between the payload scan and
`strip_machine_payloads`, so the two cannot disagree about what is fenced
or quoted.

- **Do:** route a new fast path over the same untrusted text through the
  existing sanitizer's own state, not a fresh copy of its logic.

- **Don't:** add a fast path ahead of an existing sanitizer and assume the
  sanitizer still protects it -- it has already returned by the time the
  sanitizer runs.

Two more local adversarial rounds found three further defects in that fast
path: a non-greedy `(.*?)\s*-->` regex truncated on a `-->` inside a JSON
string and fell back silently (fixed with `raw_decode()`, which parses one
JSON value from an offset regardless of string contents); a bare "no
action" on a later line beat an earlier rejection under the scan's
last-match-wins rule (fixed by anchoring the phrase to the first non-empty
verdict line and voiding it when that line still carries open-work or
rejection vocabulary); and a `CLEAN` payload with non-empty `findings` was
trusted outright (fixed by falling through to the prose scan instead;
`NOT_CLEAN` still trusts regardless of findings).

Seven review rounds found these: three local adversarial rounds (round one
authored the fast path with its own tests green; round two found the
blockquote/fence bypass in the payload scan, the regex and findings gaps,
and the first unanchored "no action" keyword; round three tightened that
anchor and found the indented-fence gap), then four Copilot rounds.
Copilot's first round found a real defect the local rounds had missed:
`strip_machine_payloads` itself still kept blockquoted lines, so a quoted
heading or keyword could win the heading and prose scans (fixed in
`5793322`, which is where the shared tracker reached both scans);
its other rounds raised comment and doc accuracy findings.
Tests went 138 -> 160.
Round one's own tests all passed, and it would have shipped the
quoted-payload bypass unreviewed -- the argument for the adversarial round
over a green suite alone.

**A stray fence can hide the verdict and the payload together, and the
recovery re-runs the whole classifier rather than reading the payload
(gha#1021).**
A review that quotes a diff in a three-backtick fence, where one diff context
line is itself a fence (a space, then three backticks), has that fence closed
early.
The diff's own closing line then opens a fence that hides everything up to the
next closer (Morrison-Lab/mds#194).
Both scans blank fenced lines, as GitHub renders them, so the review classified
`no-verdict`.
The fence handling stays CommonMark-correct.
Instead, when neither scan finds a verdict, `unclosed_fence_rerun` finds the
last unquoted review-data marker.
When that marker is fenced, it blanks the bare opener of the fence holding it
and runs the script again over that text.
When the marker is visible, there is nothing to recover and no re-run happens.
A clean answer from the re-run counts only when the last payload names the
40-hex `HEAD_SHA` exactly, which `record()` enforces in the child, a mode the
parent selects with an argv flag rather than the environment.
A non-clean answer stands as it is.

**The first draft read the hidden payload directly, and that reintroduced
the lesson recorded just above.**
The adversarial review found three false-CLEAN paths, each turning a
fail-closed `no-verdict` into `clean=true`: a retraction heading after the
payload (gha#857's shape), a contradicting label tail (gha#863's), and a
no-new-diff claim on unreviewed commits (gha#965's).
Every guard against them lives in the main path, and a bespoke payload reader
inherited none of them.
The re-run inherits all of them by construction, and a test pins each one.
The opener must be bare, since one with an info string is code the reviewer
meant, and the commit match is exact, since a 7-hex prefix of a PR's own head
can be ground out cheaply.
The residual that is left is a bare-fenced example payload naming the head in
full, on a review with no verdict of its own.

**The re-run may only reveal lines, never hide one.**
Blanking one opener re-pairs every fence after it, so a second fence error
after the payload can make the child fence a line GitHub shows.
The second review round built that case: a visible no-new-diff claim was
fenced in the child, so gha#965 never saw it, and the review read clean.
So the script walks the fences of both texts and refuses the re-run when the
child fences any line the parent left visible.

Three mutations survive, and each means another gate still holds.
Dropping the marker's line anchor still leaves a blockquoted payload
untrusted, because the child's own payload scan skips blockquoted lines.
Admitting the re-run's `no-verdict` answer leaves `clean=false`, and changes
the slug only on the `unrecognized` call site.
Letting a fenced marker above a visible last one pick the target is caught by
the reveal-only check: blanking a closed example's opener turns its closer
into an opener, which hides the visible payload below it.
A related latent quirk is recorded rather than fixed: `strip_code_spans` runs
over the whole text before fence tracking, so three-backtick fence lines can
pair as code spans and unfence a region.
That is why a first repro with an even number of fence lines classified clean
on `main`.

**`permission_denials_count` can be absent from the real execution file even
though `claude-code-action` prints it to the job log, because the log line is
a display value the action computes, not a field it always writes to disk.**
gha#531 was observed on a real run: the printed log read
`"permission_denials_count": 5`, but the saved execution file's `result`
object carried no such key at all -- only `permission_denials`, an array of
5 denial-detail objects.
Reading `.permission_denials_count // "MISSING"`
alone therefore read `MISSING` and defaulted to the 999999 sentinel, which
wrongly excluded the run from the gha#185 stub-retry even though the real
count (5) sat right at the threshold.
The fix falls back to
`permission_denials | length` when the scalar is absent/null but the array
is present, tried only after the scalar so every scalar-only fixture is
unaffected; `permission-denials-array-only-low-count.json` and
`permission-denials-array-only-high-count.json` pin both directions (within
and above `max_denials`), confirmed to fail pre-fix by running them against
the pre-#531 script.

**That same array is what the log was throwing away, and the count alone reads
as a different failure than it is.**
gha#540: a `permission_denials_count=24` warning names no tool, so two readers
of one log reached a wrong cause for the same failure
(Morrison-Lab/ai-config#1773), and a 12-denial run on Morrison-Lab/wai#83 left
a hypothesis -- sub-agent spawns, or file reads? -- that one line of log would
have settled.
A red check with only a number on it reads as "the reviewer gave up" rather
than as a permissions gap with a specific fix.
So `check-review-execution.sh` now summarizes `permission_denials` beside the
count (`Denied tools: Taskx6 Bashx3 WebFetchx2`) with one argument sample per
tool, and repeats both in the over-threshold annotation, which is the line a
triager reads without opening the job log.
Four things constrain any change to it.
The summary is emitted **where the count is computed**, not inside the
over-threshold branch the issue proposed: the low-count case is retried and can
stub a second time, so it needs the same diagnostic.
Summary and sample come from **one** jq pass emitting two lines, because they
share the grouping and the ordering -- computing them separately meant two
traversals and two copies of `group_by | sort_by` that could drift into
disagreeing about which tool leads, which is `detect-review-request`'s
two-copies-of-one-pattern problem at expression scale.
The sample takes one entry **per tool group**, ordered like the summary and
capped at the leading three groups, rather than the first three distinct
arguments overall -- a globally-unique list is ordered by the argument text, so
the commonest tool can drop out of its own sample entirely (the first draft
summarized six `Task` denials and then showed none of them).
The summary itself stays uncapped, so a fourth tool is still counted even
though it is not quoted.
Token-shaped literals are redacted from the sample, because Actions masks a
configured `secrets.*` value in a run log but not a credential the agent
constructed itself.
And a result carrying a scalar count with **no** array -- the exact mirror of
the gha#531 case above, and what `stub-gha198-high-denial-count.json` already
was -- reports `names unavailable` rather than an empty list, which would read
as "nothing was denied".

**`denials` is three-valued, and the reporting is the first consumer that has
to care.**
It is a real `0`, a real positive count, or the `999999` sentinel, which means
**unknown** rather than "a great many".
Both pre-existing gates want unknown to read as unsafe, so collapsing it into
the positive case is exactly right for them -- which is what makes the
conflation invisible to a reader of that code, and what the gha#540 reporting
then inherited by writing its own guard as `denials != 0`.
The two gates ask "may this be trusted?", where erring toward no is free.
A log line asserts something *about* the run, and there erring is not free:
an unparseable count says nothing about whether any denial occurred, so
reporting it as the no-array case told a **clean passing run** it had denials
(`is-error-success-with-verdict.json`, whose count is JSON `null`).
So knownness is tracked as its own `denials_known` flag rather than
re-derived from the magic number, the unknown case gets its own wording, and
one `denied_note` feeds both the log line and the annotation so they cannot
describe the same run differently.
Note what the negative test could not see: `must_not_log`'s original entry was
`genuine-finished-review.json`, whose count is a literal `0`, so the branch
never fired for it under either version and the assertion passed while the bug
was live.
A fixture with a **null** count is the one that discriminates, which is the
same lesson as the vacuous `names unavailable` needle below -- a negative
assertion is only worth the fixture that can actually reach the branch.
(gha#544 review, caught by the reviewer rather than by this suite.)

**Its coverage needed a new kind of assertion, and the first draft of one
passed vacuously.**
Everything `run-fixture-tests.sh` asserted before keyed on the exit code, a
`GITHUB_OUTPUT` line, or the posted `review_text_file`; what gha#540 changed is
what the script **logs**, which none of those can see.
`must_log`/`must_not_log` are that assertion -- substrings the combined
stdout/stderr must and must not contain -- and they matter more than their
size suggests, since a dropped tool name regresses into a quiet log rather
than a broken check.
All five mutations were confirmed to turn the suite red (dropping the
redaction, sorting alphabetically instead of by count, making the sample
globally unique, deleting the `names unavailable` line, and emitting the
summary only above the threshold), which is how the fourth one was caught not
being: the assertion had been the bare phrase `names unavailable`, and the
over-threshold annotation carries that phrase too as its own
`${denied_summary:-...}` fallback, so it passed with the log line deleted.
It is anchored on the whole line now.
Read that as the general shape rather than as one fixture's detail: a needle
short enough to appear in a second, unrelated code path tests neither.

**A test for one redaction pattern must be reachable by ONLY that pattern, and
getting this wrong three times in one session is what makes it worth a rule.**
gha#543 moved `denied_tools` from a masked run log to an unmasked PR comment,
so gha#548's review round 2 widened the chain to six patterns.
Each new one was measured leaking before the fix and redacted after.
The hard part was not the patterns; it was the tests.
A credential written into an `Authorization:` header is caught by the generic
header backstop whatever vendor prefix it carries, and one written into URL
userinfo is caught by the userinfo pattern -- so a case built either way passes
with the pattern it exists to test deleted.
That happened to the Anthropic case, then again to the modern-PAT case after
the first fix, then again when the PAT was moved into userinfo.
Only a mutation sweep found it each time, because every version looked
plausible and every version passed.
So carry each credential in a form no other pattern can reach: a bare
assignment or a file write, never a header and never a URL.
A sibling pattern is one way to make such a case vacuous.
The other is a **later stage of the same path** (gha#571, gha#574): a guard that
rejects for a second reason -- a missing file, an empty value, a type check -- fails
the input whether or not the alternative under test exists.
So a negative case must be built so the code **succeeds** when the thing being
tested is removed, not merely fails differently.
Simulate both ways before trusting it.
The same sweep found `github_pat_` had no case at all -- a pre-existing pattern
whose deletion turned nothing red.
And pair the set with a benign command that must survive untouched, since a
redaction that ate the diagnostic would satisfy every leak assertion while
destroying what gha#540 added the names for.

**The redaction mutation is the one whose fixture cannot be committed**, so
`run-fixture-tests.sh` builds that one at run time and assembles the token from
a literal prefix plus a generated body.
The committed-fixture rule two paragraphs down is the reason, in the form that
has no undo: `check-secrets` scans this repo's own **history**, so a
credential-shaped string in a committed file trips that scan for good, and
deleting the file later does not reach the commit that introduced it.
Generating it is the same move the `test-coverage` R-package fixture makes for
a different scanner, applied to the one input that must never land in a commit
at all.

**A sixth mutation is about the summarizer itself rather than its output, and
it is the one worth reading if only one is.**
Every `jq` lookup in both filters is `?`-suppressed.
That is not defensive habit: a denial entry whose `tool_input` is a **string**
rather than an object makes a bare `.tool_input.command` raise
`Cannot index string with string`, and under this script's `set -e` that aborts
the whole run at exit 5 -- before the verdict check, before `review_text_file`,
before anything.
So the check goes red carrying a jq error in place of whatever the review
actually concluded, which is strictly worse than the missing-names problem
gha#540 set out to fix.
Reproduced directly (exit 5, empty `GITHUB_OUTPUT` past the count) rather than
reasoned about, and pinned by `permission-denials-malformed-entries.json`,
whose expected outcome is the ordinary `fail-stub` -- the assertion is that the
review still gets classified, not that some log line appears.
The general shape is the one `detect-review-request` already records for its
oversized-body E2BIG: an optional diagnostic must not be able to redden the job
it is diagnosing.
One further constraint follows from where those comments live.
Both filters are single-quoted shell strings, so a comment inside them must
carry **no apostrophe** -- one closes the string, and the first draft of that
very comment failed `bash -n` by writing a possessive.

**Fixing the guard alone leaves the check red, which is why gha#520 touched the
workflow too.**
`claude-code-action` exits 1 on any `is_error` result, quota exhaustion
included, and the `Run Claude Code Review` step carried no
`continue-on-error` -- so the job failed on that step regardless of what the
guard concluded afterwards.
gha#350 had already made the guard *run* in this case; what it did not do was
stop the step's own failure from deciding the job.
Read a green `fail-check` step alongside a red `claude-review` job as this
shape rather than as a contradiction: the guard's verdict and the job's
conclusion were reached by different steps.
`Resolve final review outcome` is documented as the only step that genuinely
fails the job, and the retry attempt already carried the flag, so attempt 1
was the odd one out.
Note that `outcome` is read *before* `continue-on-error` applies, which is what
lets the retry keep gating on `steps.claude-review.outcome == 'success'`
unchanged.

**Four fixtures pin the gha#551 background-agent kind, and the fourth is the
one the first three cannot replace.**
A no-verdict run whose transcript carries an EXECUTED background `Agent`/`Task`
spawn -- a `tool_use` block whose input's `run_in_background` is absent or
`true`, with no matching `permission_denials` entry -- classifies
`failure_kind=background-agent` and does NOT write `stub_review`, so the
gha#185 retry never fires for it.
`stub-background-agents-executed.json` (explicit `true`) and
`stub-background-agents-omitted-param.json` (parameter omitted; it defaults to
true, and an omitted parameter is exactly what the gha#550 deny rule cannot
match) pin the `!= false` test's two positive arms.
`stub-sync-agents-only.json` is the over-matching negative: an all-synchronous
fan-out that stubbed for an unrelated reason must stay a retryable `stub`.
`stub-denied-bg-spawns-in-transcript.json` is the subtraction's own
discriminator -- both spawns appear in the transcript AND in
`permission_denials`, which is what a real denied call looks like post-#550,
so none executed and the retry survives.
That fourth fixture exists because a mutation sweep proved the first three
cannot see a dropped subtraction: the gha#550 spawn-denial fixtures carry no
transcript `tool_use` blocks at all, so `executed = uses` and
`executed = uses - denied` agree on every fixture that predates it.
One meta-lesson from the same sweep, recorded because it produced three
vacuously-green mutation results in one sitting: a mutation applied by string
replacement must be CONFIRMED to have changed the file (`git diff --quiet`
before running the suite), and the restore step must restore COMMITTED work
-- a `git checkout` after each mutation, run against a not-yet-committed
implementation, silently reverts the implementation itself, and every later
"mutation" then tests the detector's absence rather than the targeted edit.
Commit first; mutate second.

**Applying a mutation is not aiming it, and per-case branches are where the
two come apart.**
The note above catches a mutation that never reached the file.
A mutation can reach the file, change it, and still tell you nothing --
because the line it changed is not the line the test exercises.
That happens the moment an implementation grows per-case branches: mutating
one arm of a `case` leaves every test whose input takes a different arm
green, which reads exactly like "the suite does not pin this" when the suite
pins it fine.
Measured on gha#742, where two of five mutations "survived" for this reason
alone -- one mutated the `-` arm while the test's candidate took the `*` arm,
and one replaced a guard's `return 1` with an assignment that happened to
stay correct for the input under test.
So state which case each mutation is supposed to break BEFORE running it, and
read a survivor as a question about the mutation first and the test second.

**Two fixtures pin the gha#550 spawn-denial exclusion, and the pair is the
point rather than either one.**
`spawn-denials-only-retryable.json` carries an 8-spawn fan-out whose denials
are all deliberate: the raw count clears the threshold while the
starvation-relevant count is zero, so it must stay a retryable `stub`.
`spawn-denials-plus-starved-calls.json` carries those same 8 beside 6
genuinely-starved `gh api` calls and must still classify `high-denial`.
Without the second, an exclusion that simply zeroed the count would pass.
Confirmed by mutation rather than assumed: reverting the gate to the raw count
turns the first red and leaves the second green.

`.github/actions/parse-workflow-ref/tests/run-tests.sh` exercises the
extracted `parse-workflow-ref.sh` (see Layout above) offline against a tag, a
branch, and a full-SHA ref; CI runs it as a step in the same
`review-fail-check` job in `_selftest.yml` (gha#191).

`review-fail-check` also runs `run-review-guard` (see Layout above) itself via
a real `uses: ./.github/actions/run-review-guard` step against the
`genuine-finished-review.json` fixture, asserting it produces a non-empty
`review_text_file` output -- and a second such step against a stub fixture,
asserting the `stub_review` output comes back `true`. Unlike the fixture
tests above (which invoke `check-review-execution.sh` directly), these prove
the composite action's `github.action_path`-relative resolution of that
script, and its output passthrough wiring, actually work -- a gap that let
gha#191's `job_workflow_ref` regression (gha#196) go unnoticed: the
sed-parsing logic was unit-tested, but nothing exercised the real `uses:`
call end-to-end. `run-claude-review-attempt` (see Layout above) has no
equivalent selftest coverage -- it wraps a live `anthropics/claude-code-action`
call, which isn't something a selftest job can exercise offline; it's
validated the same way the inline step it replaced always was, by real PR
reviews once merged and released.

`.github/workflows/scripts/tests/run-sum-costs-tests.sh` exercises
`sum-costs.sh` (see Layout above) offline against a table of
`(cost-a, cost-b)` pairs, including both-empty and one-empty cases; CI runs
it as a step in the same `review-fail-check` job. `review-fail-check` also runs
`extract-total-cost` and `sum-costs` themselves via real `uses:` steps (the
same `github.action_path`-resolution proof the `run-review-guard` e2e steps
give), asserting `extract-total-cost` surfaces the right cost for a real
fixture and stays silent for a missing file, and `sum-costs` surfaces the
right total for a real `uses:` call (gha#219 review finding 5).

`.github/workflows/scripts/tests/run-detect-review-request-tests.sh` exercises
`detect-review-request.sh` (see Layout above) offline against a table of
comment bodies: the phrasings that must dispatch a review, the ones that must
not (a quote-reply, an `@claude` request that merely contains the word
"review", `reviewer` as a whole different word), a multi-body call, and
stripper-failure propagation under `set -e` (gha#451).
CI runs it as a step in the `review-fail-check` job, which also calls
`detect-review-request` itself through two real `uses:` steps -- the same
`github.action_path`-resolution proof the `run-review-guard` /
`extract-total-cost` / `sum-costs` e2e steps give, plus the one thing the
offline tests cannot reach: the base64 round-trip on the `bodies-file` path,
built by that job with the same `jq ... | @base64` pipeline `claude.yml` uses.
As with `request-dependabot-review` below, `claude.yml`'s own layer above the
composite is not covered -- it calls the action via `Morrison-Lab/gha/...@v2`,
which does not resolve until `@v2` is advanced past this capability's merge.

`.github/workflows/scripts/tests/run-detect-bot-mention-tests.sh` covers the
quoted-mention gate the same way, and `review-fail-check` also calls
`detect-bot-mention` through two real `uses:` steps -- one quoted mention, one
genuine -- for the same `github.action_path`-resolution proof.
Both directions are asserted deliberately: the only behaviour this gate can
cause is a skip, so the negative case is the bug and the positive case is what
stops the fix from silencing real requests.
Read its `true` rows as the guard rails rather than as filler.

`.github/workflows/scripts/tests/run-mention-filter-tests.py` pins the gha#554
job split that moved that decision out of the agent job.
`_selftest.yml` cannot invoke `claude.yml` (that would be a live agent run),
so the suite reads the workflow YAML and executes the `proceed` step's own
script against a table: a real mention dispatches, a `match=false` quoted /
code-span / fence mention does not start the agent job, and an allowlisted
assignment still dispatches with no mention.
It also asserts the wiring that would silently undo the split --
`claude` needing `mention-filter`, the agent `if:` requiring `proceed ==
'true'` rather than `!= 'false'` (`!= 'false'` fail-opens an empty
output from a successful filter job, and is the second half of
`always() && != 'false'`), `outputs.proceed`
reading the proceed step rather than `match` (which would kill
assignment-without-mention), the detect step's `if:` omitting
`workflow_dispatch`/`schedule` (four empty bodies print `false`), the
proceed step having no `if:` (a match-nonempty gate would skip it on
dispatch/schedule and fail-close unattended runs), those two
events still admitted at the job `if:` (gha#245), the trusted-author
association gate living on `mention-filter` now that the agent job's only
`if:` is `proceed`, `ubuntu-latest` rather than `inputs.runs-on`, no caller
checkout, no concurrency group on the filter, and detect-bot-mention living
only in the filter job.
CI runs it as a step in the same `review-fail-check` job.
The composite already exists at `@v2`; this suite pins the *workflow* job
split by reading `claude.yml`, not by invoking it.
`claude.yml@v2` itself picks the split up only when the major tag slides,
the usual reusable-workflow lag, not a new-composite bootstrapping gap.

`.github/workflows/scripts/tests/run-strip-non-invoking-markup-tests.sh`
covers the stripper that matcher now pipes its bodies through, as a table of
`(input, expected output)` pairs rather than of verdicts.
CI runs it as a step in the same `review-fail-check` job in `_selftest.yml`.
It is a separate suite because the stripper already has two consumers
(`detect-review-request` and `detect-bot-mention` / `mention-filter`) and
because its failure modes run in both directions: under-stripping
dispatches on quoted text, over-stripping swallows a real request.
So the table pins both, and the cases that matter most are the ones a
verdict-level test cannot distinguish -- an unclosed backtick run left alone,
a shorter run failing to close a longer fence, a dropped block *not* joining
its neighbouring lines.
Three of its cases exist because gha#345's first review round found the
corresponding gaps by hand-tracing the awk against CommonMark: a span whose
delimiters sit on different lines, a 4-space-indented delimiter that must not
close a fence, and an indented code block, which the first draft did not
handle at all.
Each was reproduced end to end through `detect-review-request.sh` before the
fix and again after, since all three were under-stripping -- the direction
that dispatches a review off quoted text.
Their counterweight is the pair of cases asserting that an indented list
continuation and an indented line with no blank line before it are *kept*:
that is the over-stripping direction, which drops a genuine request.
Two of the new cases in the matcher's own table were checked against
`main`'s pre-fix script to confirm they fail there, per the regression-test
rule in
[`Morrison-Lab/ai-config`'s `shared/workflow/ardi.md`](https://github.com/Morrison-Lab/ai-config/blob/main/shared/workflow/ardi.md);
the first draft of the double-backtick case passed pre-fix for an unrelated
reason (trailing prose after the keyword already blocked the match), so it
was rewritten to end the line and re-checked.

`.github/workflows/scripts/tests/run-classify-push-failure-tests.sh` exercises
`classify-push-failure.sh` (see Layout above) offline against a table of push
outputs: the verbatim GitHub App rejection gha#360 was filed over, its PAT and
OAuth App wordings, two non-fast-forward phrasings, and cases that must fall
through to `other` (a protected-branch decline, an auth failure, an empty
log).
It also pins the four-part output contract the composite parses -- `kind=`,
`withhold-patch=`, `headline=`, blank line, advice -- and that the headline
stays a single line, since it reaches an `::error::` annotation.
The composite reads each field by fixed line offset, so a reordering breaks
it silently; that is why the shape is asserted rather than only the values.
The one assertion worth reading as a guard rail rather than filler is that a
generic failure's advice does **not** name `WORKFLOW_TOKEN`: the value of
naming the secret comes entirely from naming it only when it is the cause.
CI runs the suite as a step in the `review-fail-check` job, which also calls
`report-push-failure` itself through four real `uses:` steps with
`dry-run: true` -- one per classified `kind` (`workflows-permission`, a
backtick-free `other` case, `no-push-attempt`, and the `push-protection`
case, whose assertion is that no patch is rendered) -- the same
`github.action_path`-resolution proof the other
e2e steps give, plus the two things the offline table cannot reach: the patch
generated from a live checkout, and the credential redaction.
Those steps run **last** in that job because they commit a throwaway file to
the checkout, which is what gives `git format-patch` a real one-commit range
to render (a merge commit would render as nothing, since `format-patch` skips
merges).
As with `detect-review-request`, `claude.yml`'s own layer above the composite
is not covered -- it calls the action via `Morrison-Lab/gha/...@v2`, which does
not resolve until `@v2` is advanced past this capability's merge.

`.github/workflows/scripts/tests/run-classify-gemini-failure-tests.sh`
exercises `classify-gemini-failure.sh` (see Layout above) offline against a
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
Layout above), so a test asserting the *opposite* would be asserting a
regression.
CI runs this suite as a step in the new `gemini-review-fail-check` job, which
also calls `report-gemini-failure` itself through two real `uses:` steps with
`dry-run: true` -- one quota-or-auth fixture, one genuine (`other`) fixture --
proving `github.action_path` resolution end-to-end, the same proof
`run-review-guard`'s/`report-push-failure`'s own e2e steps give.
Kept as its own job rather than folded into `review-fail-check` above, so a
failure here is attributable at a glance -- the same one-capability-per-job
split `phi-tests`/`new-line-breaks-tests` already use.
As with `report-push-failure`, `gemini.yml`'s/`gemini-code-review.yml`'s own
consumption of this composite via `@v2` is not covered here -- it does not
resolve until `@v2` is advanced past this capability's merge.

`.github/workflows/scripts/tests/run-compose-review-failure-report-tests.sh`
exercises `compose-review-failure-report.sh` (see Layout above) offline.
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
marker form passes under every mutation, which is the same vacuous shape this
file records two paragraphs down for `must_not_log`.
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

`.github/workflows/scripts/tests/run-check-credential-shape-tests.sh` exercises
`check-credential-shape.sh` (see Layout above) offline against a table of
credential values.
The **negative** cases are the ones to keep if the suite is ever trimmed, which
inverts this file's usual advice for a detector: everywhere else an
over-cautious verdict is free, and here it is the expensive error, because a
`true` answered too eagerly blocks review for a consumer whose credential works
today.
So a plain token, a trailing newline, a leading newline, surrounding spaces, and
an empty value must all pass through untouched.
Three mutations were confirmed to turn it red rather than assumed to --- dropping
the trimming (4 failures), disabling the detector outright (7), and matching only
newlines rather than any whitespace (3).
Read those counts off the suite's own `N of 14` summary line rather than by
counting `::error::` lines, which is how the first draft of this paragraph
reported each one inflated by one: the summary is itself an `::error::` line,
so a `grep -c` over them counts a fourteenth thing that is not a case
(gha#687 review finding 4).
The two-line contract assertion compares the line count **arithmetically**,
which is portability rather than taste: BSD/macOS `wc -l` pads its output with
leading spaces, so a string comparison against `"2"` failed all 14 cases on a
maintainer's own machine while CI stayed green (gha#688).
A suite meant to be runnable off-runner failing off-runner is the least visible
failure available, and a red local run reads as the change under test having
broken something.
No other site in the repo compares a raw `wc -l` result as a string, but the
enumeration needs three buckets rather than two: three sites compare
arithmetically (`run-classify-opencode-run-tests.sh`,
`run-classify-gemini-failure-tests.sh`, `run-classify-push-failure-tests.sh`),
four strip the padding first with `tr -d` (`check-junk-files.sh` twice,
`claude.yml`, `inject-canonical-urls/action.yml`), and three never compare at
all, interpolating the count into a message where the padding is harmless
(`_selftest.yml` twice, `claude.yml`).
That third bucket is why "every other site compares safely" would have been
false: those three avoid the bug by not being a comparison.
CI runs it as the `credential-shape` job in `_selftest.yml`
--- on a `[ubuntu-latest, macos-latest]` matrix since gha#690,
so the BSD/GNU `wc` padding class the suite exists to catch
is exercised on BSD userland rather than only narrated ---
kept separate from
`review-fail-check` so a failure is attributable at a glance --- the same
one-capability-per-job split `phi-tests` and `gemini-review-fail-check` use.
That job also calls the composite through three real `uses: ./...` steps, for the
`github.action_path`-resolution proof the other composite e2e steps give plus the
one decision the composite makes for itself, which the offline table cannot
reach: combining two secrets into a single verdict.
`claude-code-review.yml`'s own `@v2` consumption of the new composite is the usual
bootstrap gap until the tag slides.

`run-compose-review-failure-report-tests.sh` gained the `bad-credential` kind
alongside it, and its two **negative** assertions are the ones worth reading.
That kind is the only one where no review process ever started, so the shared
opening paragraph's "finished without producing" would be false of it, and both
the denied-tools line and the cost line would describe a run that never happened
--- "not recorded" would send a triager to look at permissions on a run that
never reached them.
Both suppressions were confirmed load-bearing by mutation, which matters more
than usual here: a negative assertion written against an empty output passes
under every mutation, and the first draft of these did exactly that (the test
helper is `$COMPOSE`, and `$compose_script` silently produced no output under the
suite's `set -uo pipefail`).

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
pin -- this file's own mis-aimed-mutation lesson, met while writing the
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
guard records above.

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

`.github/workflows/scripts/tests/run-detect-pr-workflow-edits-tests.sh`
exercises `detect-pr-workflow-edits.sh` (see Layout above) offline against
a table of changed-file lists: a top-level workflow, the caller workflow,
a nested `workflows/scripts/` path, a composite `action.yml`, and an
unset `PR_CHANGED_FILES` (must fail closed).
CI runs it as a step in `review-fail-check`, which also calls
`detect-pr-workflow-edits` through a real `uses: ./...` step on
pull_request events for the `github.action_path`-resolution proof.
That e2e asserts the composite's `workflow_edits` matches an independent
classify of the same PR (the scripts the composite wraps), not merely
that the output is the string `true` or `false` --- a detector that
always returned `false` would still pass the boolean-only check on a
workflow-editing PR.

`.github/workflows/scripts/tests/run-workflow-edit-guard-tests.sh`
exercises the inline workflow-edit dispatch guard (gha#915) offline:
it asserts matching for top-level workflow YAML, rejection of nested
`workflows/scripts/` paths and composite `action.yml` files, CRLF handling
via `tr -d '\r'`, and resistance to `set -o pipefail` fail-open under
large changed-file inputs (>100k bytes) across repeated trials.
CI runs it in the same `review-fail-check` job.

`.github/workflows/scripts/tests/run-list-pr-changed-files-tests.sh`
exercises `list-pr-changed-files.sh` against a stub `gh`: a complete
two-file list succeeds, a list shorter than `changed_files` fails
closed, reaching or exceeding the endpoint cap fails closed (gha#917),
targeting a non-default base branch fails closed (stacked PR, gha#916),
and a missing or non-numeric `changed_files` fails closed.
CI runs it in the same `review-fail-check` job.
The truncated-list case is the one to keep if the suite is ever trimmed:
GitHub's files endpoint caps at 3000 and still returns 200, so treating
that response as complete would dispatch `--ref` at an unknown tree.

`.github/workflows/scripts/tests/run-restore-default-branch-workflows-tests.sh`
exercises `restore-default-branch-workflows.sh` against throwaway git
repos in `$TMPDIR`: a modified workflow plus a PR-only file must be
replaced/deleted, a missing `DEFAULT_BRANCH` fails closed, a ref with no
`.github/workflows` tree drops the PR copy, sets the marker, and exits 0 (gha#904),
and a pathspec-only checkout is shown not to delete the PR-only file (so the `rm -rf` is
load-bearing).
CI runs it in the same `review-fail-check` job.
There is no live `uses:` of the restore composite against this checkout:
restoring this repo's own `.github/workflows/` mid-selftest would clobber
later steps.

`.github/workflows/scripts/tests/run-workflow-audit-tests.py` covers the
three workflow-wide audits `_selftest.yml` runs and the discovery module
beneath them (gha#716, gha#720, gha#1007).
The first two used to be inline `run:` blocks in `_selftest.yml` grepping
`.github/workflows/*.yml`; they are now `audit_workflow_token_usage.py` and
`audit_workflow_action_pins.py`, sharing `workflow_discovery.py` with
`run-permissions-docs-tests.py` and `run-workflow-job-guard-tests.py`.
That is one copy of the discovery rule in the repo rather than four places for
it to drift back to `*.yml` only --- which is the drift #712 and #716 each
fixed separately, in two of those four.

The third, `audit_pr_diff_base.py` (gha#1007), fails any workflow that hands
`github.event.pull_request.base.sha` to a step by any route: it scans every
string in the workflow outside the `on:` block and the workflow's own
`name`/`run-name`, so `with:`,
`run:`, `env:` at any level, matrix values and job outputs are all covered.
It also scans commented-out `key: value` lines as raw text, because PyYAML
drops comments and the `examples/` stubs show their optional `with:` values
commented out; a prose comment explaining the pattern is not flagged.
`_selftest.yml` runs it over `.github/workflows` and, in a second invocation,
over `examples/`; the suite itself exercises fixtures only.
On `pull_request` the checkout is GitHub's merge ref, built on the base
branch's current tip, and the payload's `base.sha` can lag that tip, so a
diff from it scans the base's newer commits as if the PR added them
(Morrison-Lab/lds#184 measured 12 extra commits).
A diff base is `HEAD^1`, the merge commit's first parent.
`actions/checkout`'s `ref:` is exempt, because checking out the base commit
itself, as `version-check.yml` does, is not a diff.
Unlike the two audits above, this one deliberately reads `run:` text too:
GitHub expands `${{ }}` inside a `run:` block, so an interpolation there is a
real use rather than inert heredoc content.

`audit_credential_helper.py` (gha#2019) runs in the same job, over the workflows and every `action.yml`.
git hands a token in a URL to every configured credential helper, and the runner user's helper is shared by all jobs on that runner.
A stale cache daemon also prints `fatal:`, which the gh-pages deploy actions read as a failed push.
So a job that uses one of those actions sets an empty `credential.helper` through `GIT_CONFIG_COUNT` in its `env:`,
and a git command that takes a token in a URL is written `git -c credential.helper= push ...`.
Reviewers: the audit does not read `.sh` files, so check a script that builds such a URL by hand.

**Parsing replaced grepping because a line anchor cannot see either thing that
matters here.**
`^\s*uses:` matches the continuation form and not `- uses: ...`, and this repo
writes both --- three action references, all in `altdoc-multiversion-docs.yml`,
were exempt from the pin audit on that basis alone (measured 2026-08-28 against
`main` at 7719d04; two further `- uses:` lines match textually but sit inside
`_selftest.yml` heredocs and are not references).
Widening the anchor is not the fix: two of the five lines it newly matches are
`_selftest.yml`'s heredoc-written fixture workflows, which are text inside a
`run:` block rather than references GitHub resolves.
A walk over parsed `jobs.*.steps[].uses` and `jobs.*.uses` sees both spellings
by construction and cannot reach heredoc content at all.
The same argument applies to the token audit, which now tells `token:` from
`submodules-token:` by key rather than by what precedes the colon.

**Testing the discovery is not testing the audits, and this repo's own tree is
why.**
It carries 63 `.yml` workflows and zero `.yaml` ones, so a consumer reverted to
a `*.yml`-only glob leaves every check green --- the audits pass because there
is nothing for the wider glob to find, not because discovery works.
Each audit therefore gets a fixture whose violation lives in a `.yaml` file.
Those cases are the ones to keep if the suite is ever trimmed, alongside the
negative ones: an unparsable workflow is an error rather than a clean file, an
empty or missing directory fails closed rather than returning an empty list,
`submodules-token:` is not flagged, and a `uses:` inside a `run:` block is not
a reference.

`run-permissions-docs-tests.py` gained two cases of its own (10 and 11).
The first is end-to-end: a `.yaml` reusable workflow that discovery misses is
absent from the expected read-only set, so a doc *correctly* listing it reads
as "listed but the workflow does not exist".
The second asserts `discover_workflows` directly, so reverting it cannot be
"fixed" by widening the glob to everything.
Every case that predates them names only `.yml` fixtures, which is why none of
them could see the gap.

**Both audits refuse a malformed workflow rather than walking past it.**
An absent or wrongly-typed `jobs`, `steps`, `with`, or step entry means the
audit examined nothing in that file, which is not the same as finding nothing
in it --- the parsed-walk version of reading grep's exit 2 as exit 1.
`actionlint` catches these too, so this is defence in depth rather than the
only detector, but an audit that reports clean over a file it never walked is
the exact failure both of these exist to prevent.

**The token audit is deliberately not scoped to `actions/checkout`.**
That action is the canonical case rather than the only one: any action handed
this secret through a `token:` input is being trusted to authenticate against
the caller's own repository, which is precisely what it cannot do.
Scoping to one action name would also miss a fork, a wrapper composite, or a
rename, and the two errors are not symmetric --- a false negative ships a
broken checkout to a consumer, a false positive is a one-line conversation on
a PR.
The reported line names the step's action so a genuine exception is
recognizable at a glance, and a test pins the breadth so narrowing it later is
a decision rather than a silent regression.

**Two matches are anchored deliberately, and a bare `in` gets each wrong in
opposite directions.**
The self-exemption is `Morrison-Lab/gha` or `Morrison-Lab/gha/...`, not a bare
prefix, which would also exempt `Morrison-Lab/gha-evil` --- somebody else's
repository, under an exemption that exists to say the code is ours.
The secret test is the identifier `SUBMODULES_TOKEN` on word boundaries, not a
substring, so `NOT_SUBMODULES_TOKEN` is a different secret rather than a
blocked workflow.

**The reference is classified before its pin is validated.**
A repository action or reusable workflow is pinned by a 40-character Git
commit; a `docker://` image by an `@sha256:` digest.
Accepting either form everywhere is the easy mistake and passes
`actions/checkout@sha256:...` and `docker://alpine@<40hex>`, neither of which
resolves to anything.
A `docker://` ref pinned only by tag still fails.

**The token audit walks job-level `with:` and `secrets:`, not only steps.**
A reusable-workflow caller passes values down through those blocks, and the
regex this replaced matched any line-leading `token:` and so covered them
incidentally.
A parsed walk that visits only `steps` would have been a coverage regression
wearing a refactor's clothes --- which is the general risk when replacing a
text scan with a structural one, since the text scan's reach was never written
down anywhere.
Input keys are compared case-insensitively, because GitHub's runner resolves
an action's inputs that way --- so a `Token:` that reads as a different key here
is the same input there, and matching case-sensitively would leave a one-keystroke
bypass of the whole audit.
`secrets: inherit` is the one legitimate scalar in either block and is skipped;
a scalar `with:`, or a `secrets:` naming anything else, is refused, because
skipping every string would leave a block the audit never examined reported as
clean.
A `token:` whose value is a list or mapping is refused for the same reason,
while a number or boolean --- which an input may legitimately be --- is not.

**The suite mutes each audit's own output.**
An expected failure still prints `::error::`, and GitHub renders every one as
an annotation, so an unmuted suite decorates a passing job with a dozen errors
it deliberately provoked.

CI runs all of this in the `lint-checkout-tokens` job, unit tests first.
Nineteen mutations were confirmed to turn a named case red rather than assumed
to, enumerated so the count is checkable against the list rather than asserted
over it:

1. a `*.yml`-only discovery, read by the audit suite;
2. the same, read by the permissions-docs suite;
3. a dropped empty-directory guard;
4. a swallowed parse error;
5. a pin regex accepting any `@ref`;
6. a skipped step-level `uses:` walk;
7. a token lookup matching any key containing `token`;
8. a bare-prefix self-exemption;
9. a substring secret match;
10. a skipped malformed `steps`;
11. a tolerated missing `jobs`;
12. a skipped non-string step-level `uses:`;
13. a pin regex rejecting a `docker://` image digest;
14. a pin test accepting either form everywhere;
15. a token walk skipping job-level blocks;
16. a refused `secrets: inherit`;
17. a skip of every scalar block rather than of `secrets: inherit` alone;
18. a tolerated container-valued `token:`;
19. a case-sensitive input-key match.

`.github/workflows/scripts/audit_example_concurrency.py` closes gha#809:
a caller-level `concurrency:` group that the called reusable workflow also
declares deadlocks the run, and the failure is unusually hard to diagnose.
**How it presents is not settled, and the two recorded instances disagree.**
gha#437's presented as a cancelled run, which is how GitHub documents the
condition -- it cancels with a message naming the group and both sides
(`Canceling since a deadlock for concurrency group '...' was detected between
'top level workflow' and '...'`, quoted verbatim in
[rhysd/actionlint#538](https://github.com/rhysd/actionlint/issues/538),
which asks actionlint to detect the condition statically).
The `ucdavis/hac.sap` instance instead presented as a nested job with no
runner, no steps, and no log.
Whether that is a second failure mode, a difference between the caller's and
the callee's view of the same cancellation, or a misreading of the run page
has not been established here, so do not repeat either observable as the
general case without checking the run in front of you.
gha#437 recorded the mechanism for the review family; gha#654 then added
`group: gh-pages` to `quarto-publish.yml`'s deploy job without touching
`examples/quarto-publish.yml`, which still told consumers to declare the
same group at the top level, so every publish run on a consumer that copied
the stub failed silently and the site stopped updating
(`ucdavis/hac.sap`, run 33604968678).
The audit walks every workflow file under `examples/` AND under
`.github/workflows/` (both extensions, through `workflow_discovery`),
treats any job-level `uses:` naming one of our reusable workflows as a
call, resolves it to the workflow file it names, and fails on any
caller-level group that the called workflow also declares, at either of ITS
two placements -- the callee's jobs and the callee's own top level; a caller
naming a workflow file this repo does not carry is an error rather than a
skip.
**Within those two roots the population is derived from the `uses:` edge
rather than from a hand-maintained list of caller filenames (gha#821).**
Until gha#821 it was the `examples/` stubs alone, so this repo's own
dogfood callers -- `website-publish.yml` and the preview family, which call
the same gh-pages workflows the stubs do -- were subject to the identical
deadlock and never examined.
The two roots are exhaustive for this repo rather than an arbitrary pair:
GitHub runs nothing outside `.github/workflows/`, and `examples/` is the
stub set consumers copy.
Reading the edge within them needs no new argument and picks a new caller up
the moment it lands; the cost is that the audit
reads every workflow in the repo rather than 49 stubs, and a malformed
workflow anywhere under `.github/workflows/` now fails this audit too, as it
already fails the token and pin audits.
An empty or missing `--workflows` root is refused rather than reported as
zero dogfood callers, so a mistyped root cannot read as a population that is
merely small.
A reusable workflow is a candidate caller like any other file and
contributes nothing when it calls none of ours.
The summary names both roots and the calls found
(`examined 114 workflow file(s) (49 under examples, 65 under
.github/workflows); found 61 call(s) ...` on `main` at the time of
gha#854), so a population that silently shrank back to the stubs alone
reads differently from one that examined the dogfood callers.
Under a default-branch restore of `.github/workflows/` the audit skips with
a notice, as every sibling audit here does (gha#598, gha#765): the files on
disk are then the default branch's callers rather than the PR's.
**Caller-level means two placements, not one.**
A top-level block covers the whole run and so covers the calling job, and
a block on the calling job itself is the same collision written one level
down -- `concurrency:` is valid on a job that `uses:` a reusable workflow,
gha#811's review reproduced the audit exiting 0 over such a block on the
live tree -- that the two then deadlock is inferred from the mechanism (a
group is a group, wherever the caller declares it) rather than observed, and
actionlint#538's record covers a caller top level against a group the callee
supplies, not a caller-authored job-level block.
Only the CALLING job's own group counts: a matching group on some other
job of the stub serializes those two jobs and never waits on the callee,
so reporting it would be a false positive, and a test pins that.
The summary line counts calls actually COMPARED rather than walked past,
since most stubs carry no caller-level group at all and a count that
included them would read the same after the comparison was gutted.
**The CALLEE side has two placements too**, and checking only its jobs missed
one: a reusable workflow's own top-level `concurrency:` applies to the calling
job, so a caller group matching it deadlocks exactly as a job-level one does.
`bump-dev-version.yml` is this repo's live example of a `workflow_call`
workflow carrying one, and before gha#811's review the audit walked past it.
**The audit is one level deep, while GitHub permits four.**
A callee job that itself calls another of our workflows is not compared.
Eleven workflows here do call another of ours, but none of those eleven
declares `workflow_call:`, so none can be a callee and no nesting is
reachable from a stub -- a limit rather than a live gap.
**Groups are compared across their evaluated candidate runtime values
(gha#822).**
Literal string equality alone covered only constant names like `gh-pages`.
Expressions inside `${{ }}` are evaluated across their ternary
(`cond && branch1 || branch2`) and fallback (`A || B`) alternatives with
whitespace normalized.
This checks expression-valued groups for potential runtime collisions:
the review workflows' per-PR groups (`claude-review-${{ ... }}` and siblings)
fail when a caller reintroduces a matching PR-scoped group, and
`altdoc-multiversion-docs.yml`'s `build` job group (whose expression
resolves to `github.event.pull_request.number` or `github.ref`)
collides when a caller requests `altdoc-multiversion-docs-${{ github.ref }}`
or the PR-number equivalent.
Unclosed `${{` and empty `${{ }}` expressions fail closed (exit 2).
EVERY non-string scalar group is refused rather than compared, not the
subset that happens to survive `str()`.
YAML's scalar resolution is lossy, so the audit cannot recover what the
author wrote: measured against `yaml.safe_load`, `010` arrives as 8, `0x10`
as 16, `1_000` as 1000, `+5` as 5, `1:30` as 90, `true` as `True` and `1.10`
as 1.1.
The suite tries nine spellings; all nine resolve to a non-string and are
refused, and the seven listed here are the ones that come back from `str()`
as a plausible name the author never wrote, which is what makes them
dangerous rather than merely wrong.
Comparing any of those against a callee group written the same way is a
silent false negative, in the one function whose contract is to refuse what
it cannot evaluate, and the remedy is one pair of quotes, which the message
asks for.
Its first live run found a second collision the issue had not listed,
`examples/report-failure.yml`, which is why the check is derived from the
tree rather than from the issue's list.
`run-audit-example-concurrency-tests.py` builds throwaway stub-and-workflow
pairs per case, since the repo's own tree must never carry the collision;
the negative cases (no top-level block, a different group, a callee with no
job-level group, and a group on a NON-calling job) are the ones to keep,
because without them the audit would fail every stub the moment any
workflow gained a concurrency block.
One case exists purely to pin the `*.yaml` half of the population, which
neither another case nor the live run can reach -- `examples/` holds only
`*.yml`, so reverting the glob leaves everything else green, verbatim the
class this file documents for `workflow_discovery` above.
The gha#821 cases write the CALLER into the workflows directory rather than
`examples/`, which is the dogfood shape: a top-level and a job-level
collision there are each reported, a `.yaml` caller there is in the
population, a dotfile there is not parsed, and the examined and call counts
include it.
The one to keep from that group is the top-level collision, since every
older case's collision lives in a stub and narrowing the population back to
`examples/` alone leaves all of them green.
Three more checks run the audit over the LIVE tree, asserting that it
passes, that its summary counts both roots, and that its call count meets a
textual floor, with each figure derived from the tree at test time rather
than written into the suite.
**That floor is BOTH roots' `uses: Morrison-Lab/gha/...` lines, not the
dogfood ones alone**, which is the correction gha#854's review made: the
summary reports one total across both roots, and the 49 stub calls clear a
floor of 12 by themselves -- so the dogfood-only floor stayed cleared after
the dogfood callers were dropped from the population entirely, and could
never have gone red.
A floor of zero dogfood calls is a failure in its own right, since it would
make the assertion vacuous from the other direction.
The live block, and only it, is skipped under a default-branch restore,
where the sibling suites skip outright: every other case builds its own
throwaway tree, so only these three read what is on disk.
The listing those figures come from is deliberately a second implementation
rather than a call to `discover_workflows`, since an expected value computed
by the code under test agrees with it by construction.
Nine mutations were confirmed to turn a named case red, rather than assumed
to.
The population narrowed back to `examples/` (the top-level dogfood collision
case); the collision check skipped for a caller outside `examples/` (the
same case); a `*.yml`-only listing on the workflows side (the `.yaml` caller
case); dotfiles listed as callers (the dotfile case); the audit's restore
skip dropped (the restore case, whose fixture collides, so the skip is what
makes it exit 0); the `found N call(s)` clause dropped from the summary (the
call-count case, plus the live floor); the job-level caller check dropped
(the job-level dogfood collision case); the empty-`--workflows` guard
dropped (the empty-workflows-dir case); and the live block's own restore
skip dropped (the live cases, run with `GHA_WORKFLOWS_RESTORED=1`).
Each mutation was applied to a COMMITTED file, confirmed applied with
`git diff --quiet` before the suite ran, and restored with
`git checkout --` afterwards, per this file's own mis-aimed-mutation rule.
Two mis-aimed mutations turned up along the way, and both read as an absent
test rather than as a bad mutation.
The call-count one reworded the clause without removing the number.
The live-block one set `GHA_WORKFLOWS_RESTORED=1` while `run_live` was
clearing that variable for its own subprocess, so the guard could not be
reached by that route at all -- the mutation was fine and the FIXTURE was
wrong, which is why `run_live` now inherits the environment.
Both restore routes are exercised: the environment variable, and a real
`.github/workflows/.restored-from-default-branch` marker, which is what CI
actually drops.
The non-mapping-job guard is declared TWICE (in `job_groups` and in
`callee_calls`), so a single-site mutation survives the suite and only
mutating both turns its case red; read that survivor as the other site still
holding rather than as missing coverage.
CI runs it as the `example-concurrency` job in `_selftest.yml`, unit tests
first, then the live audit.

**`_selftest.yml` audits `examples/*.yml` with `actionlint` alongside repository workflows (gha#840).**
`actionlint` without arguments audits only `.github/workflows/`, which left caller stubs unlinted in CI until #823 was discovered manually.
The `lint-workflows` job in `_selftest.yml` passes `examples/*.yml` to `actionlint -shellcheck ""` after auditing `.github/workflows/`, ensuring all 49 example caller stubs conform to GitHub Actions syntax, expression validation, and reusable workflow caller schemas.

`.github/workflows/scripts/audit_capability_versioning_docs.py` closes
gha#730: every capability that ships past the frozen `@v1` snapshot must be
named in each hand-restated versioning-list region -- README.md's
`## Versioning` section *and* its nested `### Pinning third-party actions`
subsection, `website/versioning.qmd`, and this
file's own "About this repo" -- and that restatement has drifted on four
separate occasions (gha#181, gha#374, gha#728 rounds 1 and 2) because every
prior fix checked the lists against each other, or against whichever files
happened to already be in that round's diff, rather than against a ground
truth outside all of them.
The population is derived from `.github/workflows/*.yml` file existence,
never from any list: deriving it from a list only checks lists against each
other, which is exactly the failure mode that let gha#728 through (every
list agreed with every other list, and all of them were wrong).
A capability's actual pinned tag is read from its own `examples/<name>.yml`
self-reference, since that stub is what a consumer copy-pastes and a wrong
tag there is self-defeating independent of anything this script checks --
picking the right line among several in one stub (`claude-code-review.yml`
and `report-failure.yml` each reference an unrelated `Morrison-Lab/gha/...`
path before their own) is done by matching the path segment naming the
capability, not by taking the first self-reference in the file.
Each prose location is a hand-registered `(file, start heading, end
heading)` region rather than a free-text scan of the whole file, because a
README capability *table* entry and a README *versioning-list* entry are
different sections of the same file that must not be conflated -- a
whole-file presence check would have missed gha#728's own case, since
`check-code-similarity` was present in the table while absent from the
list.
Both markers must be found or region extraction refuses outright, so a
renamed heading surfaces as a loud failure rather than silently narrowing
the blind spot to nothing.
Only the missing direction is checked, never the reverse: a region also
names some `@v1` capabilities on purpose, to say they were audited and
confirmed unchanged, and a first draft that also flagged those as "stale"
produced exactly the false-positive noise the issue's own abandoned
prototype (21 false positives per file) was scrapped over.
Presence within a region is an exact backtick-delimited token match, never
a word-boundary regex -- `\bgemini\b` matches inside `gemini-code-review`
too, since a word boundary sits on both sides of the substring there, and
matching the literal `` `gemini.yml` `` or `` `gemini` `` token sidesteps
that without a lookaround.
Both spellings are checked at every site (bare `name` and `name.yml`)
because that is exactly what gha#728's second round missed: the grep used
to find round 1's gaps was keyed to the `.yml` spelling, and this file's own
list names capabilities bare.
`.github/workflows/scripts/tests/run-audit-capability-versioning-docs-tests.py`
builds a fresh fixture tree per case from the module's own `REGIONS`
registry (never a second hard-coded copy of it), and its cases are the
usual mix of positive and negative: a capability listed everywhere passes,
one missing from a single region produces exactly one finding naming that
region, a `@v1` capability is never required to be listed (and being listed
anyway still isn't flagged), the `gemini` / `gemini-code-review` substring
trap is asserted directly against `is_listed`, `extract_pin` picks the
right line out of several self-references and raises on an ambiguous or
absent one, `discover_population` excludes a workflow file with no
matching example and an example with no matching workflow file (the
`assemble-news` shape) and refuses an empty overlap outright, and
`extract_region` refuses when either heading marker is missing.
Three mutations were confirmed to turn the suite red rather than assumed to:
`is_listed` always returning `True`, `extract_pin` taking the first
self-reference instead of matching by name, and `extract_region` falling
back to end-of-file instead of refusing when the end marker is absent.
CI runs the suite as the `versioning-docs` job in `_selftest.yml`, unit
tests first, then a real invocation of the script against this repo's own
tree -- the same "unit tests, then the live self-check" structure
`lint-checkout-tokens` uses just above.
This audit run against the live tree at PR time found four capabilities
(`ai-code-review.yml`, `antigravity-code-review.yml`, `gemini.yml`,
`gemini-code-review.yml`) missing from README's main `## Versioning`
paragraph -- present in `website/workflows.qmd`'s equivalent, so the drift
had already happened silently -- plus `small-model-agent.yml` missing from
the `### Pinning third-party actions` subsection; both are fixed in the
same PR.

`.github/workflows/scripts/tests/run-trigger-bugbot-review-tests.sh`
exercises `trigger-bugbot-review.sh` (see Layout above) offline against a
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
`gemini-code-review.yml`'s dispatch guard posts a skip notice on fork/Dependabot
PRs so delivery classification matches it as well (gha#573).
CI runs the suite as the `review-delivery` job in `_selftest.yml`, which also
calls `install-gha-scripts` through two real `uses: ./...` steps: one
installing the classifier and running it on a marker body, for the
`github.action_path`-resolution proof the other composite e2e steps give, and
one asserting a path-bearing filename is refused.
`ai-code-review.yml` does not call any of this yet -- a new composite cannot
gain its first `@v2` caller in the PR that introduces it, so the wiring waits
on the tag slide and is tracked in gha#569.

`.github/workflows/scripts/tests/run-save-pr-diff-tests.sh` exercises
`save-pr-diff.sh` offline against stubbed `gh` outcomes, asserting successful diff
saving, empty diff handling, command failure, and partial output cleanup;
mutation tests verify `rm -f` and non-empty `-s` checks are load-bearing.
CI runs it as the `save-pr-diff` job in `_selftest.yml`, calling the
`.github/actions/save-pr-diff` composite action through a real `uses:` step
and asserting a non-empty saved diff path (gha#568).

`.github/workflows/scripts/tests/run-resolve-major-tag-tests.sh` exercises
`resolve-major-tag.sh` (see Layout above) offline against throwaway git repos;
`.github/workflows/scripts/tests/run-check-tag-drift-tests.sh` exercises
`check-tag-drift.sh` (see Layout above) offline against throwaway git repos,
asserting zero-drift, N-commit-drift, no-semver-tag, and missing-major-tag behavior;
CI runs both in the `tag-drift` job of `_selftest.yml`.

`.github/workflows/scripts/tests/run-build-reviewer-args-tests.sh` exercises
`build-reviewer-args.sh` (see Layout above) offline against a table of
reviewer-list inputs, including comma-only, whitespace-padded, and
doubled-comma cases; CI runs it as a step in the `dependabot-review` job.
That job also runs `build-reviewer-args` itself via a real `uses:` step (the
same `github.action_path`-resolution proof the `run-review-guard` /
`extract-total-cost` / `sum-costs` e2e steps above give), asserting it
surfaces the correctly trimmed and split JSON array for a real call. Unlike
those other e2e steps, this one can't also exercise
`request-dependabot-review.yml`'s own reusable-workflow layer end-to-end yet:
that workflow calls `build-reviewer-args` via `Morrison-Lab/gha/...@v2`, which
won't resolve until `@v2` is advanced past this capability's merge (the same
`test-coverage` bootstrapping gap the Layout section's `_selftest.yml`/
local-ref paragraph describes) -- so `dependabot-review` tests the composite
directly, the same
"local composite, not the full reusable-workflow chain" precedent `coverage`
below uses for `test-coverage.yml` (gha#253 review: missing selftest coverage
for a new workflow with real side effects, precedented by the `sync-pr` job's
`open-sync-pr` no-op test).

`.github/workflows/scripts/tests/run-select-existing-issue-tests.sh` exercises
`select-existing-issue.sh` (see Layout above) offline against a table of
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

`.github/workflows/scripts/tests/test-description-version.R` exercises
`description-version.R`'s `read_version`/`versions_equal`/`bump_dev_version`
functions offline against 15 cases, including the 3-vs-4-component version
boundary (a freshly-cut release starts its next dev cycle at `.9000` rather
than bumping a 4th component that doesn't exist yet) and the `.9999` ->
`.10000` carry, mutation-verified against a deliberately broken bump rule so
the suite is confirmed to actually catch a regression rather than pass
vacuously. CI runs it, plus real `uses:` calls to both `bump-dev-version` and
`check-dev-version` with `dry-run: true`, as the `dev-version` job in
`_selftest.yml` -- the same `github.action_path`-resolution proof the other
composite e2e steps above give, and asserting `check-dev-version`'s outcome
differs between a matching and a mismatched `DESCRIPTION` pair (the
`check-equation-renders` precedent for a pass/fail composite). Neither
reusable workflow's own `@v2` composite reference resolves pre-merge (the
bootstrapping gap `dependabot-review`/`open-failure-issue` above hit too),
and `bump-dev-version.yml`'s real run is a write side effect selftest can't
exercise, matching `sync-pr`'s own no-op-only precedent -- so this job
covers the composites directly rather than the reusable workflows as a
whole, which is exactly the gap gha#390's own review found in
`version-check.yml` (a checkout resolving against the *calling* repo rather
than gha's own; see Layout above).

`.github/actions/inject-canonical-urls/tests/test_inject_canonical_urls.py`
covers the canonical injector (see Layout above) offline, generating its HTML
fixtures into `tmp_path` rather than committing them -- committed HTML under a
tests directory gets swept into the `bib` and `phi` jobs' repo-wide scans, the
same trap the `test-coverage` R-package fixture records below.
CI runs it as the `canonical-urls` job in `_selftest.yml`, kept separate from
`altdoc-docs` so a failure is attributable at a glance.
That job also calls the composite through two real `uses: ./...` steps -- one
release-style, one preview-style -- the `github.action_path`-resolution proof
`run-review-guard`'s own e2e steps give, and the one thing the unit tests
cannot reach, since they call the script directly and so cannot see whether
`action.yml` wires its inputs through at all.
Six mutations were confirmed to turn the suite red, and the first is the one to
keep if it is ever trimmed: making the canonical always point at `/latest-tag/`
regardless of whether the page exists there.
That is the issue's own open decision point, and the failure it produces is
silent -- a canonical to a 404 looks fine in the generated HTML and is only
wrong at the indexer.
The others cover dropping the `404.html` exclusion, dropping the
already-tagged skip, canonicalizing a preview instead of marking it `noindex`,
dropping the base-URL trailing-slash normalization, and dropping the `https://`
guard.

The `altdoc-docs` job in `_selftest.yml` exercises
`generate-altdoc-version-dropdown`, `generate-altdoc-landing-page`, and
`resolve-altdoc-base-url` (see Layout above) directly against a throwaway
fixture: a separate git-init'd
package directory (not this checkout) with two release tags, asserting the
composite picks the correct latest/previous tags and dev version and rewrites
the navbar "Versions" block and root-redirect HTML correctly.

It calls `generate-altdoc-version-dropdown` four times, over three fixtures.
Twice over the one above: first with no `current-version`, covering the
inference path and the dev-build labeling, then with
`current-version: v0.1.0`, covering an explicit release build. That second
call also proves two things only a re-run can: that the generated-by marker
keeps the block findable after the first run replaced its
`- text: Versions` anchor, and that the navbar badge is replaced rather than
stacked.

The third call uses a **clone** of that fixture, whose own `DESCRIPTION`
is bumped to `0.2.0.9000` while `origin/main` still holds `0.1.0.9000`. That
is the only way to pin the PR-preview divergence described in the Layout
section above -- the menu's label and badge naming the branch's version while
the `/dev/` entry names the default branch's. A unit test cannot reach it:
`resolve_current_version()` takes one version, and the split between
`local_version` and `dev_version` lives in `generate_version_dropdown.py`
itself (gha#308 review). `navbar_version.py`'s own pytest suite
(`generate-altdoc-version-dropdown/tests/test_navbar_version.py`) covers the
label resolution and YAML rewriting offline; the job runs it alongside
`generate-altdoc-landing-page`'s.

A fourth call, over a fresh clone of the same fixture, pins the
`release-tags` input (gha#287): passed `v9.9.9` (a tag the fixture repo was
never actually tagged with, alongside its real `v0.1.0`), the composite must
use that list as-is rather than falling back to its own `gh api`/`git tag`
discovery, so `latest-tag` comes back `v9.9.9`.
This is what proves the `release-tags` passthrough is load-bearing rather
than a no-op default: every other call in this job leaves `release-tags`
empty and no `github-token`, so it exercises the composite's own `git tag`
fallback instead -- a different mechanism from `altdoc-multiversion-docs.yml`'s
"Determine latest stable release tag" step, which only ever calls `gh api`
with no `git tag` fallback of its own.
On the production path (the real workflow calling the real composite) only
the workflow step's `gh api` call ever runs; the composite's own discovery,
in either form, never fires there once `release-tags` is set.

The same job also covers the `legacy-paths` 404 redirect at three levels:
`generate-altdoc-landing-page/tests/test_legacy_redirects.py` (pytest, the
`old=new` parsing and its fail-fast validation), a real `uses:` call to the
composite with `legacy-paths` set, and
`generate-altdoc-landing-page/tests/run-redirect-js-tests.mjs`, which
*executes* the generated page's redirect script under node with a stubbed
`window` against a table of request paths. That last one exists because the
Python tests can only assert the mapping reaches the page as text -- whether
a given request then lands in the right place is a separate question, and
getting it wrong is silent (a bad redirect still renders a plausible
not-found page). Its table includes the paths that must *not* redirect: a
genuinely missing page under `/dev/` would otherwise bounce forever.

It does not
exercise the full `altdoc-multiversion-docs.yml` reusable workflow end-to-end
(the render + multi-target `gh-pages` deploy is a real write side effect
selftest can't run); that layer is validated by real consumer usage once
merged and released, the same precedent `dependabot-review`'s
reusable-workflow layer follows just above.

## GitHub access in remote / web sessions

Claude Code on the web (and other remote/CI sessions) runs in a sandbox where the
`gh` and `glab` CLIs are **not installed** and there is no direct GitHub API
access. Skills and built-in commands that tell you to "use `gh`" --
`/review`,

`/code-review --comment`, `/security-review`, `/verify`, PR babysitting, PR
creation -- only work if their GitHub steps are translated to the GitHub MCP tools
(`mcp__github__*`). When a skill or command instructs a `gh`/`glab` command in
such a session, substitute the equivalent MCP tool below. (In a local session
where `gh` is on `PATH`, use `gh` as the skill describes.)

This repo is `Morrison-Lab/gha` (moved there from `d-morrison/gha`), so MCP
calls use `owner: Morrison-Lab`, `repo: gha`.

**Use whichever owner the session was scoped with, not whichever one is
current.** A session's GitHub access is pinned to the repository name it was
started with, and the two names are not interchangeable at the tool layer even
though they are the same repository:

- A session scoped to the old `d-morrison/gha` keeps working, because the API
  follows the transfer redirect server-side. Passing `owner: Morrison-Lab` to
  that session fails with `Access denied: repository "morrison-lab/gha" is not
  configured for this session`, and `add_repo` cannot rescue it -- it refuses
  the cross-owner add outright.
- Some endpoints return `301 Moved Permanently` to the old name rather than
  following it, so a call can fail on the redirect alone. If one does, the
  answer is usually a different route to the same fact, not a different owner
  string.

So read the allowed-repositories list in the session's own context before
assuming an owner, and if the scoped name is the old one, keep using it.

**A Cursor Cloud Agent's `@claude review` / `/review` comment is not a
human collaborator comment.**
It posts as `cursor[bot]` with `author_association: NONE`, so the default
OWNER/MEMBER/COLLABORATOR gate skips the run (the workflow may still wake
and report every job `skipped`).
This repo's dogfood callers admit `cursor[bot]` on the caller-side `if:`;
`claude.yml`'s `trusted-bot-logins` input is the matching reusable-workflow
allowlist (default `[]`).
Until `@v2` carries that input, do not pass it in `with:` -- an unknown
`workflow_call` input fails the job at the call gate for every mention.
Prefer `/review` from `cursor[bot]` once `claude-review.yml` on `main`
admits that login: that path is entirely in the caller and does not wait
on a tag slide.
A human OWNER/MEMBER/COLLABORATOR `/review` or `@claude review` remains
the reliable workaround on any older pin.

**An agent session's own review requests take the `/review` path too, and a
direct `workflow_dispatch` is the trap that looks like it works.**
A Claude Code remote/web session acts as `claude[bot]`.
Its pushes carry `sender.type == 'Bot'`, so the reusable workflow's automatic
`pull_request` path skips every `review /` job.
A `workflow_dispatch` it issues itself does start a run --- that `if:` admits
`workflow_dispatch` unconditionally --- and `claude-code-action` then
short-circuits on the triggering actor, because `allowed-bots` defaults to
`github-actions[bot]` alone.
Measured on `Morrison-Lab/ai-config`, 2026-09-18.
Every dispatch with `triggering_actor: claude[bot]` --- all four that repo has
ever had --- packed `failure-kind: short-circuit`, `attempts: 1`,
`total-cost-usd: 0.0000`, `SELF_MOD: false`, with the "Run Claude Code Review"
step lasting 35ms:
[35267489584](https://github.com/Morrison-Lab/ai-config/actions/runs/35267489584),
[35268075963](https://github.com/Morrison-Lab/ai-config/actions/runs/35268075963),
[35312346178](https://github.com/Morrison-Lab/ai-config/actions/runs/35312346178),
[35312509759](https://github.com/Morrison-Lab/ai-config/actions/runs/35312509759).
The four `triggering_actor: github-actions[bot]` dispatches checked in the same
window reviewed normally:
[35311949751](https://github.com/Morrison-Lab/ai-config/actions/runs/35311949751),
[35312775441](https://github.com/Morrison-Lab/ai-config/actions/runs/35312775441),
[35312827292](https://github.com/Morrison-Lab/ai-config/actions/runs/35312827292),
[35312866850](https://github.com/Morrison-Lab/ai-config/actions/runs/35312866850).
Derive the population rather than recalling it:
`actions_list` `list_workflow_runs` on `claude-review.yml` filtered to
`event: workflow_dispatch`, read for `triggering_actor.login`.
A zero-cost short-circuit is also gha#368's signature, so read the actor
before reading the failure kind --- retrying reproduces this one exactly.
`claude[bot]` is therefore on `dispatch-on-comment`'s login allowlist: that
job's own dispatch runs under `GITHUB_TOKEN`, so it re-enters as
`github-actions[bot]` and clears both gates without loosening either.

- **Do:** post a `/review` comment from an agent session, and read the
  acknowledgement's link to the dispatch run.
  A PR that edits top-level workflow YAML gets no acknowledgment and no run,
  because the dispatch is skipped for such PRs (gha#921) while its job still ends green.
  Re-run all jobs of that PR's last `pull_request` review run instead
  (`POST .../actions/runs/<id>/rerun`), as gha#2272 needed after a quota failure.

- **Don't:** dispatch `claude-review.yml` directly from one --- the run
  starts, costs nothing, and fails.

- **Don't:** widen `allowed-bots` to admit `claude[bot]` instead; that admits
  the actor into every dispatched review rather than into the one path whose
  requester was checked.

**Some of these sessions have no local git checkout at all** (not just a missing
`gh` CLI) -- there is no working tree to run `git commit`/`git push` against, so
every change (branch, file edit, PR) must go through the MCP write tools below.
Editing a file means: `mcp__github__get_file_contents` first to get its current
blob `sha` (required on every update, not just the first -- re-fetch it after
each write since it changes on every commit), then
`mcp__github__create_or_update_file` with the **full** new file content (it
replaces the whole file, there is no patch/diff mode) and that `sha`. A stale
`sha` (from before another commit landed) fails the write -- re-fetch and retry
rather than guessing.

| Operation / `gh`/`glab` command | GitHub MCP equivalent |
| --- | --- |
| `gh pr list` | `mcp__github__list_pull_requests` |
| `gh pr view <n>` | `mcp__github__pull_request_read` (`method: get`) |
| `gh pr diff <n>` | `mcp__github__pull_request_read` (`method: get_diff`) |
| changed files in a PR | `mcp__github__pull_request_read` (`method: get_files`) |
| `gh pr status` / `gh pr checks` | `mcp__github__pull_request_read` (`method: get_status` / `get_check_runs`) |
| `gh pr create` | `mcp__github__create_pull_request` |
| read PR conversation comments | `mcp__github__pull_request_read` (`method: get_comments`) |
| read inline review comments | `mcp__github__pull_request_read` (`method: get_review_comments`) -- also returns `threadId`s |
| post a top-level PR comment | `mcp__github__add_issue_comment` |
| post inline review comments | `mcp__github__pull_request_review_write` (`method: create`, no `event`) → `mcp__github__add_comment_to_pending_review` per comment → `mcp__github__pull_request_review_write` (`method: submit_pending`) |
| reply to a review comment | `mcp__github__add_reply_to_pull_request_comment` |
| approve / request changes | `mcp__github__pull_request_review_write` (`method: create` with `event`) |
| resolve a review thread | `mcp__github__pull_request_review_write` (`method: resolve_thread`, `threadId: <id from get_review_comments>`) |
| `gh issue list` / `gh issue view <n>` | `mcp__github__list_issues` / `mcp__github__issue_read` |
| read a file / repo contents | `mcp__github__get_file_contents` |
| create/edit a file (no local checkout) | `mcp__github__create_or_update_file` -- needs the target branch, full new file content, and the file's current blob `sha` (from `get_file_contents`) if it already exists |
| create a branch (no local checkout) | `mcp__github__create_branch` |
| CI runs & job logs | `mcp__github__actions_list`, `mcp__github__actions_get`, `mcp__github__get_job_logs` |
| watch / stop watching PR activity | `mcp__github__subscribe_pr_activity` / `mcp__github__unsubscribe_pr_activity` |
| `glab mr ...` (GitLab) | N/A -- this repo is on GitHub; use the tools above |

Posting inline comments requires a **pending review to already exist** before
`mcp__github__add_comment_to_pending_review`; create the pending review first, add
each comment, then submit once at the end. Watch and respond to PR activity with
`mcp__github__subscribe_pr_activity` / `mcp__github__unsubscribe_pr_activity` (not
`gh pr checks --watch`).

### Reading repos outside the session's MCP scope

A task often needs files from a *sibling* repo (e.g. `d-morrison/qwt`) that the
session's GitHub MCP tools aren't scoped to -- those calls fail with
`Access denied: repository … is not configured for this session`. **Don't report
the repo as inaccessible from that alone.** First try the raw HTTP URL directly:
any **public** repo's files are fetchable with `curl` (or `WebFetch`) at
`https://raw.githubusercontent.com/<owner>/<repo>/<branch>/<path>`, which works
even when `gh` and the MCP tools don't. (This is how qwt's standalone workflows
were obtained to port them faithfully into the reusable workflows for #44/#45.)
Only fall back to "can't access it" -- or to whatever session tooling can add a
repo to scope, if any -- after the raw fetch also fails (private repo, or the
network policy blocks the host).

**A 403 from a *rendered* docs site is not the same as the content being
inaccessible.** A GitHub Pages / Quarto-rendered site (e.g.
`ucd-serg.github.io/lab-manual/coding-style.html`) can reject `WebFetch` (for
reasons unclear -- possibly anti-scraping) even though the *source* file it
was built from is a plain file in a public repo. Don't conclude the content is
unreachable -- find the source path (often the same repo, e.g.
`coding-style.qmd` for `coding-style.html`, sometimes with `_`-prefixed
included fragments) and raw-fetch that instead using the same
`<path>`-includes-its-extension template above, e.g.
`https://raw.githubusercontent.com/<owner>/<repo>/<branch>/coding-style.qmd`.
(Confirmed this way that `ettbc`'s `.lintr.R` predates
`UCD-SERG/lab-manual`'s move to a shared `lms` linter package (source:
[`UCD-SERG/lab-manual/.lintr.R`](https://github.com/UCD-SERG/lab-manual/blob/main/.lintr.R),
which calls `lms::default_linters()` from a package defined in that repo's own
`lms/` subdirectory) -- the manual's own docs page 403'd, but its `.qmd`
source and the referenced `.lintr.R` file both fetched cleanly.)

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
Comparing the count of `failure`-level annotations on the PR head with the
count on `main`'s tip is enough for negative controls (gha#1698: 242 on both).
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

## Updating a Dependabot PR's branch is what makes it reviewable

The bot-exclusion gate above keys on `github.event.sender.type != 'Bot'`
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

## A verification instrument that a duplicate key silently passes is not verifying anything

While fixing gha#823, a sweep of `examples/*.yml` stubs checked whether each
stub's commented `with:` block would uncomment into valid YAML, using
`yaml.safe_load` plus `isinstance(job.get('with'), dict) and
len(job['with']) >= 1`.
That reported exactly one broken file.

It was wrong: PyYAML's non-strict loader silently keeps the **last** of a
pair of duplicate mapping keys, so a stub whose uncommented block declares
`with:` (or an inner key) twice still parses to a valid one-key mapping and
passes the check.
Re-running with a duplicate-key-rejecting loader found five broken files:
`claude-code-review.yml`, `cursor-code-review.yml`, `gemini-code-review.yml`,
`opencode-code-review.yml`, and `small-model-agent.yml` (caught by review on
PR #841, 2026-09-07).

The general lesson: when an instrument's pass condition is satisfiable by
the exact defect it exists to detect, a green result from it is not
evidence.
Here the defect (a duplicate key) produces a valid one-key mapping, which is
exactly how "OK" was defined, so the check could not distinguish a healthy
stub from a broken one.
GitHub Actions and PyYAML both resolve a duplicate key by taking the last
occurrence silently, so the consequence in production is quiet input loss
rather than a parse error -- nothing red anywhere.

- **Do:** ask what a check's pass condition actually asserts, and whether
  the target defect can produce that same condition by accident.

- **Do:** use a duplicate-key-rejecting YAML loader (or an equivalent
  stricter parse) whenever validity is being inferred from `safe_load`
  succeeding on hand-authored or uncommented YAML.

- **Don't:** trust a verification script's "N broken files" count without
  checking whether its pass condition and the defect it is hunting can
  coincide.

- **Don't:** assume `yaml.safe_load` rejects duplicate keys -- it does not;
  it silently keeps the last one.

## Check a claim against the artifact it is about, not an adjacent one

Three review findings landed in one session (2026-09-07, PRs #841 and #842),
and all three have the same shape: an assertion about an artifact that was
never checked against the artifact itself.
Each time the author had reasoned thoroughly about something adjacent, and
each time the reviewer found the gap by fetching the live object instead.
This is the gha-specific instance of
[`Morrison-Lab/ai-config`'s `shared/workflow/verify-the-right-artifact.md`](https://github.com/Morrison-Lab/ai-config/blob/main/shared/workflow/verify-the-right-artifact.md).

1. **A YAML sweep's own pass condition, not the YAML.**
   The section directly above this one is the first case:
   a duplicate-key check whose success condition
   (`yaml.safe_load` plus a one-key mapping)
   was satisfiable by the exact defect it existed to detect,
   so the reported count (one broken stub) was wrong;
   the real count is five (gha#839, caught in PR #841 round 1).

2. **A code comment's claim about an upstream pipeline, not the pipeline.**
   `classify-review-verdict.sh` protected an intra-word underscore with a
   `\x00` sentinel and a comment asserting
   "NUL is stripped from the review text by the time it reaches here."
   That was never traced and is false:
   `check-review-execution.sh` extracts the review body with `jq -r`,
   which passes a literal NUL byte straight through,
   and Python's `errors="replace"` does not touch it either,
   since NUL is a valid single-byte UTF-8 codepoint rather than an invalid
   sequence.
   A real NUL between two words of a genuine rejection collided with the
   sentinel and scored the review clean (gha#842 round 2,
   fixed by reading the file through `.replace("\x00", " ")` instead of
   assuming the precondition).

3. **A PR's claim about a linked issue's current state, not the issue.**
   Issue #839 was retitled from "one file" to "five stubs" and carried a
   correction comment within the hour, but its body was left arguing the
   original single-file narrative for close to three hours afterward.
   PR #841's own body then asserted #839 "was corrected" while that body
   mismatch was still live.
   The reviewer fetched #839's body directly rather than trusting the PR's
   account of it (round 3), and the body was edited to match minutes later.

The common remedy is not "be more careful" --- each case involved a
thorough check, just of the wrong object.
It is: when a claim is about a specific artifact (a parsed file, an
upstream script's actual behavior, an issue's live body), fetch that
artifact and compare the claim to it, rather than to a description of it,
a summary of it, or an assumption about how its neighbor behaves.

**Mechanization status differs across the three, and that is worth
recording rather than glossing over.**
Case 1 is lexically decidable (a non-strict YAML load paired with a bare
key-count assertion), and
[`Morrison-Lab/ai-config#3344`](https://github.com/Morrison-Lab/ai-config/issues/3344)
tracks a hook for it.
Case 3's shape (a `gh issue edit --title` with no accompanying body edit,
or a PR body asserting another issue "was corrected") is a narrower
lexical pattern with no confirmed tracking issue or hook as of this
writing; check `Morrison-Lab/ai-config`'s hooks and open issues before
filing a duplicate, and file one if none exists.
Case 2 was judged **not mechanizable**: it is a domain-correctness claim
embedded in a code comment, with no decidable lexical signal separating a
checked claim from an unchecked one.
Saying so explicitly is part of the record, not a gap in it --- not
every instance of this failure class reduces to a hook.

- **Do:** fetch the parsed structure, the upstream script, or the live
  issue/PR body a claim is about, before writing the claim down.

- **Do:** name, when a fix is not mechanizable, what makes it so (no
  lexical signal, judgment-dependent) rather than leaving it unaddressed
  with no note.

- **Don't:** infer an issue's current body from its title, a comment on
  it, or another PR's description of it --- fetch the body.

- **Don't:** let a validator's own success condition go unexamined merely
  because it is "just" the check, rather than the code under review.

## A PR fixing claude-code-review.yml (or claude.yml) itself can't self-verify before merge

This repo's own dogfood workflow (`.github/workflows/claude-review.yml`)
calls `Morrison-Lab/gha/.github/workflows/claude-code-review.yml@v2` -- the
**released, floating tag**, not a local `./` ref (unlike `_selftest.yml`'s
handling of brand-new pre-release capabilities; see "About this repo" above).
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
or `@claude review` -- see the race-avoidance note above) as many times as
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

## A push touching `.github/workflows/` can fail even though `WORKFLOW_TOKEN` is wired correctly in code

If a push from `claude.yml` (or `claude-bot.yml`'s dispatch of it) fails with:

```text
! [remote rejected] ... (refusing to allow a GitHub App to create or
  update workflow `.github/workflows/<file>` without `workflows` permission)
```

this means the `WORKFLOW_TOKEN` **repository secret** is unset or lacks
`contents:write` + `workflows:write` scope for this repo -- it is not a bug in
`claude.yml`'s own token-resolution code. `claude.yml` already resolves
`PUSH_TOKEN` as `${{ secrets.WORKFLOW_TOKEN || secrets.GITHUB_TOKEN }}`, and
`claude-bot.yml` already passes `WORKFLOW_TOKEN` through; `GITHUB_TOKEN` alone
can never push a `.github/workflows/` change, so the fallback reproduces this
exact rejection whenever `WORKFLOW_TOKEN` isn't configured with the right
scope. Only someone with admin access to this repo's Settings -> Secrets and
variables -> Actions can fix it (a classic PAT with `repo` + `workflow`
scopes, or an equivalent GitHub App installation token) -- an `@claude` session
has no path to set repository secrets itself. If you hit this, don't debug
`claude.yml`'s `PUSH_TOKEN` wiring; recover by pushing the already-committed
local branch from a differently-credentialed session/human, and flag that
`WORKFLOW_TOKEN` needs to be (re)configured. (Hit twice on 2026-07-24: PR #286
fixing #285, and PR #290 fixing #289, both editing `.github/workflows/*.yml`
-- both required manual recovery; see gha#292.)

**Recovery is cheaper than that paragraph implies once `@v2` carries gha#360:
the run now posts the commits back as a patch.** `claude.yml` captures the
push output, hands it to `report-push-failure` (see Layout above), and
comments the explanation plus a `git format-patch` on the thread, so the work
comes back with `git am` instead of being redone from scratch.
Read the comment before re-doing the work; the diagnosis of the *cause* above
is unchanged, and still needs a human with admin access.

The same change closed a second, worse defect.
The rejection left the PR head SHA where it started, which is
indistinguishable from "Claude committed nothing" -- so the "Post Claude's
response if no code was committed" step ran and posted Claude's prose
describing the fixes it had just made, onto a branch carrying none of them
(gha#360, seen on
[Morrison-Lab/ai-config#805](https://github.com/Morrison-Lab/ai-config/pull/805)).
That step is now gated on the push not having failed.
When reading an older thread, treat a "here is what I did" comment as a claim
about the branch to verify rather than as a record of it, per the
SHA-comparison rule in
[`Morrison-Lab/ai-config`'s `shared/workflow/ardi.md`](https://github.com/Morrison-Lab/ai-config/blob/main/shared/workflow/ardi.md).

**A third, more direct mechanism used to produce the identical symptom without
`@v2` even entering the picture.**
`claude-code-review.yml` used to skip the review whenever the PR edited
the caller workflow (and, on dispatch, any top-level
`.github/workflows/*.yml` -- gha#386).
`review / claude-review` reported `success` with every post-guard step
`skipped`, and no verdict was produced.
Since gha#440 that skip is a `self_mod` job output and `require-review` is
gray rather than green.
gha#598 keeps the gray skip only when restoring default-branch workflow
files *fails*.
A successful restore continues into the review.
The skip is this workflow's own policy rather than an action 401: gha#580
forwards `github_token`, which skips the App-token exchange that used to fail
workflow-content validation until merge.
A green `claude-review` check is still easy to mistake for a real review.

**Reviews of workflow-editing PRs restore the default-branch
`.github/workflows/` tree after checkout (gha#598).**
`detect-pr-workflow-edits` classifies top-level workflow YAML (not
`workflows/scripts/`, not composite `action.yml`).
`restore-default-branch-workflows` then `rm -rf`s `.github/workflows/` and
checks it out from `origin/<default-branch>`, so a workflow the PR added is
deleted rather than left on disk.
`run-claude-review-attempt` passes `github_token` (`GITHUB_TOKEN`) on that
path so `claude-code-action` skips its OIDC App-token exchange and the
workflow-content check that exchange runs.
`setupGitHubToken` in `src/github/token.ts` returns early on
`OVERRIDE_GITHUB_TOKEN` and never calls `exchangeForAppToken`, which is
where the skip is thrown (anthropics/claude-code-action, read 2026-08-26).
`prepare.ts` reads that env var only for the write-permission path.
The prompt tells the reviewer that on-disk workflow files are the
default-branch copies and to take workflow diffs from the saved PR diff.
The restore drops `.github/workflows/.restored-from-default-branch` so
workflow-parsing test suites and audits detect the restore and skip rather
than measuring the default-branch copy (gha#765).

**Dispatched reviews skip dispatch when the PR edits workflow YAML (gha#921).**
Passing `--ref $PR_BRANCH` would execute untrusted PR-head workflow YAML
under repo credentials (gha#598).
Dispatching without `--ref` (or with `--ref $DEFAULT_BRANCH`) runs on the
default branch and registers check-runs against the default branch rather
than the PR head (gha#285).
Crucially, default-branch dispatches previously shared the `cancel-in-progress`
concurrency group (`claude-review-<PR>`) with the automatic `pull_request` run,
preempting and destroying the only review whose check-runs reached the PR head
(gha#921).
Dispatchers (`dispatch-review.sh`, `claude-review.yml`, `claude.yml`, `gemini.yml`,
and example stubs) now skip review dispatch on workflow-editing PRs with an
actionable notice explaining that push-triggered reviews evaluate the PR.
Review workflows also isolate default-branch dispatches into a separate
concurrency group (`claude-review-default-<PR>`) so manual dispatches cannot
preempt the PR head's `pull_request` review.

**This does not switch to `pull_request_target`.**
`pull_request` executes the PR's triggering workflow YAML.
`pull_request_target` executes the base copy and hands the job secrets plus
a write token -- a pwn-request if the job then runs code from the PR head.
Same-repo `pull_request` already has secrets.
The safe default-branch YAML for *dispatch* is "omit `--ref`".
For an automatic `pull_request` review of a PR that edits the *caller*,
GitHub has already selected that caller YAML before any step runs, so the
restore cannot un-execute it.
That path stays same-repo only (forks are skipped).
Do not "fix" it by flipping the trigger to `pull_request_target`.

**`self_mod` now means the restore failed**, not "the PR edits a workflow
file".
`require-review` still grays that case out.
A later re-run can recover if fetching the default branch was the problem.
Until `@v2` slides past this merge, consumers (this repo's dogfood caller
included) keep the pre-#598 skip: a green or gray `require-review` on an
older pin is that tag lag, not a contradiction.

**The action still carries its own workflow-content validation**, and it
does not print a literal `401`.
If restore fails, or `github_token` is not passed, a remaining content
mismatch still hits:

Splitting the offending line into a follow-up PR *would* clear the guard, at
the cost of leaving the sweep incomplete and its own docs overclaiming for a
release cycle.
(gha#329: a `timeout-minutes` hardening sweep across all 36 workflows touched
`claude-review.yml` for exactly one inserted line, and its review was silently
skipped -- caught only by noticing the job finished in 4 seconds.
Copilot, requested as a fallback, refused separately for quota, so the PR
merged on CI plus a self-review with no external verdict at all.)

**gha#580 is why the restore is paired with a token.**
`run-claude-review-attempt` forwards `github_token`
(`${{ github.token }}` from the read-only model job), so `setupGitHubToken()`
returns that token without calling `getIDToken()` or `exchangeForAppToken()`
(anthropics/claude-code-action v1.0.196 `src/github/token.ts`, measured
2026-08-26).
That exchange is where the workflow-content skip was thrown, so forwarding the
job token is what lets a restored checkout review at all.

```text
Exchanging OIDC token for app token...
##[warning]Skipping action due to workflow validation: Workflow validation
failed. The workflow file must exist and have identical content to the
version on the repository's default branch...
Exiting due to workflow validation skip
```

The action STEP reports `outcome=success` (it "gracefully skips"), runs only
~4-11s, and writes NO execution output -- so `check-review-execution.sh`
reports `Claude review produced no execution output -- treating as a failed
review`, and `claude-review` + `require-review` go RED with no verdict.
That is why gha#417 (bypass the skip without a token) was abandoned, and
why gha#598 pairs the restore with `github_token`.

Diagnostic tells for that **historical** validation skip, so an older run
log is not misdiagnosed as a `401`:

- The "Run Claude Code Review" STEP finishes in seconds (~4-11s measured)
  while writing no execution output; total job time is not a reliable tell,
  since checkout, submodules, and package installs run first and can dominate.

- Grepping the log for `401` finds nothing -- the auth failure the
  parenthetical above calls "401s" does not surface as a literal `401`
  string; grep for `workflow validation` / `Exiting due to workflow
  validation skip`, or just READ the "Run Claude Code Review" step's own
  output rather than grepping for a guessed string (per
  [`Morrison-Lab/ai-config`'s `shared/principles/fail-fast.md`](https://github.com/Morrison-Lab/ai-config/blob/main/shared/principles/fail-fast.md)).

- The validation keys on workflow CONTENT vs. the default branch, independent
  of trigger type.

The [Test changes against a template repo](#test-changes-against-a-template-repo-before-declaring-ready-to-merge)
section used to hit that same OIDC content-validation abort;
`github_token` forwarding is what skips it now (gha#580).

## GitHub suppresses pull_request workflow runs for conflicting PRs (gha#859)

GitHub Actions platform policy dictates that no `pull_request` workflows run
(neither on PR creation nor on `synchronize` pushes)
when a pull request has merge conflicts with the target branch
(`git merge-tree` shows conflict markers).
This produces a symptom easily mistaken for a review outage:
all automated checks go completely silent
without even registering a skipped run.
For a conflicting PR, review must be triggered via the `workflow_dispatch` path:

```sh
gh workflow run claude-code-review.yml -f pr_number=N
```

or after merging the base branch to resolve the conflict.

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

## A prompt instruction is a request; a permission rule is a constraint

`run-claude-review-attempt` denies `Agent` and `Task` in `--disallowedTools` and
its `--append-system-prompt` instructs the reviewer to complete the review
directly inline, because a background spawn in a headless CI run ends the turn
waiting for completion notifications that no later turn will deliver (gha#392).
That prompt instruction was originally added after gha#392, but was live,
verbatim, when the same failure recurred on `Morrison-Lab/ai-config#1744`
(run 32347489886): four background agents spawned, turn ended, no verdict,
$4.21 (gha#532).

The general point is worth keeping separate from the incident.
**A prompt tells the model what to do, and the model may not.**
When a constraint matters, look for a mechanical form of it before concluding
that a better-worded prompt is the ceiling.

Claude Code has one here, and it is easy to miss because it is newer than the
tool-name and command-prefix rules everyone knows.
Per
[code.claude.com/docs/en/permissions](https://code.claude.com/docs/en/permissions),
"Match by input parameter":

> Deny and ask rules can match a top-level input parameter on any tool with
> `Tool(param:value)`.

In gha#532, `Agent(run_in_background:true)` was deployed as a parameter-scoped
deny rule.
However, in gha#756, when the model omitted `run_in_background` in tool calls,
it defaulted to true (backgrounding) while bypassing the parameter-scoped rule
(measured on `Morrison-Lab/ai-config#2808`, runs 33526978807 [\$3.20] and
33527218652 [\$5.75] on 2026-09-01: all 4 `Agent` spawns omitted
`run_in_background` and stalled without a verdict).
Therefore, `Agent` and `Task` are denied outright in `--disallowedTools`.
In a headless non-interactive review run, the model must complete the entire
review inline in its primary context.

Five things constrain any change here.

**It is a DENY on `Agent,Task` outright.**
allow rules continue to use each tool's own specifier syntax;
an allow on `Agent(run_in_background:false)` does not work.
Denying `Agent,Task` outright mechanistically blocks both explicit-true and
omitted-parameter spawns.

**The prompt instruction reinforces the constraint.**
The prompt instruction explicitly tells the model that subagents are disallowed
and to complete the review inline, preventing stalled delegations.

**A parameter rule cannot reach a tool's primary content field.**
The same section lists them (`command` for Bash, `file_path` for Read, `url`
for WebFetch, and so on) and says Claude Code ignores such a rule and warns at
startup, because `Bash(command:rm *)` would be bypassable by a compound
command.
Use the tool's own specifier for those.

**The CLI flag parses `--disallowedTools` tool names directly.**
On Claude Code 2.1.238, `Agent` and `Task` in `--disallowedTools` are accepted
with no startup warnings and prevent subagent invocations.
(The negative control on the same version answered `Bash(command:rm *)` with
`Permission deny rule "Bash(command:rm *)" targets command as a raw string and
will not match`.)

**The denials these rules produce are excluded from the stub-retry gate, and
that exclusion is part of the fix rather than a refinement of it.**
`check-review-execution.sh`'s threshold treats a high denial count as evidence
the reviewer was **starved** of tools it needed -- its own comment says
gha#198's pattern "has repeatedly NOT recovered", which is why crossing the
threshold withholds the retry.
A denial produced by a rule this repo added on purpose is not evidence for
that, and it is not a small distortion at the sizes actually observed: the two
incidents motivating these rules were a 4-spawn and an 8-spawn fan-out, so the
second alone clears the default threshold of 5 before any genuinely-starved
call is counted.
Shipping the deny without the exclusion would therefore flip a retryable
gha#185 stub into a hard-failed gha#198 classification in precisely the
scenario the deny exists to serve.
So the gate reads a count with the intended denials removed, while every
reporting path keeps the true total -- a PR comment saying the reviewer was
denied nothing when it was denied eight times would be false, and the
denied-tools summary is what a triager acts on.
The subtraction needs the `permission_denials` array, since that is what names
tools; where only the scalar count survives (the gha#531 shape) no subtraction
is possible and the gate falls back to the raw count, classifying such a run
exactly as it is classified today.
That direction is deliberate, since assuming unnamed denials were ours would
weaken the gha#198 gate on evidence we do not have.

## A new content check must catch the example that motivated it

When a rule comes with an example (Ezra's `exr-surface-stationary-points` for `check-visualization-figures`, `check-geometric-figures`, 2026-10-26),
the check's tests include that example verbatim, and the first whole-tree run must flag it.
A trigger written from the rule's wording alone missed its own example,
because the title said "Mark every zero-gradient point on a surface" and never "visualization".
If the check misses the example, the trigger is too narrow: broaden it, then sweep the whole tree and fix what it newly finds.

## A sustained release-host outage needs a cache, not a retry

A retry step only helps when the outage is shorter than the retry window.
On 2026-11-08 the `github.com` release downloads returned 504 for hours (gha#1667),
and the Quarto action's own 20 retries, a 90-second second attempt (gha#1669) and the curl retries (gha#1668) all gave up inside the outage.
A retry PR also cannot merge during such an outage,
because the review job downloads from the same host and fails, so the PR never gets a Clean review.
Fix a download that fails for hours by serving it from `GHA_RELEASE_CACHE_DIR` through `cached_download` with a pinned sha256 (gha#1678), not by lengthening the retries.
No hook or check can detect this: whether an outage outlasts a retry window is known only after the outage.

## Enumerate the population before closing a rollout issue

A wiring or rollout issue often carries a checkbox defined by a condition,
such as "repos with no caller get one", beside boxes that name repos.
Confirming the named repos satisfies only the named boxes.
gha#1746 was closed on 2026-11-09 after six named repos were checked,
and reopened because rme, ids, and other repos with no caller were never enumerated.
Before closing, list the full population from the primitive
(the org's repositories, a search for the caller file),
and name any repo the session cannot read as unchecked.
No hook or check in this repo detects this today, because the open-ended set is known only from the issue's wording.

## Never just theorize -- investigate empirically

A hypothesis that is cheap to test must be tested before it is asserted, and
certainly before it is acted on or reported to anyone.
Naming a plausible cause is the start of the work, not the end of it.
The failure mode is not being wrong; it is being wrong *and* confident,
because a stated hypothesis reads to everyone else like a finding.

This matters most when diagnosing CI, where the authoritative answer is
almost always one call away and the plausible answer is almost always
slightly wrong:

- **Read the failure's own output before theorizing about its cause.**
  A job that fails with no logs still has an error banner on its job page,
  reachable with `WebFetch` on the run URL even when the API will not serve
  it. gha#351/#352: an org-wide job failure was attributed to an Actions
  spending limit, then -- after that was disproved -- to anything but
  billing, when the banner said
  `The job was not started because your account is locked due to a billing
  issue` all along.
- **Read the tool's config before modelling its behavior.**
  A guess at lychee's redirect handling was wrong because `301` is in
  `check-links/lychee.default.toml`'s `accept` list; two successive guesses
  at markdownlint's MD013 flagged 269 and then 31 lines against the
  linter's actual 1, because
  `lint-qmd/.markdownlint.qmd.jsonc` sets
  `{ line_length: 80, code_blocks: false, tables: false }` and markdownlint
  ignores a line with no space past the limit.
  A model of a checker is only worth using once it reproduces that checker's
  known result on a known input.
- **Prefer the run's own artifacts to your inference about them.**
  Which repositories moved in the org transfer was answerable from the lychee
  run's redirect and error lists -- `qwt`, `rme`, and `rpt` appeared in
  neither at the time, so they resolved cleanly then -- rather than from
  reasoning about which ones "probably" moved.
  (`rpt` has since moved to `Morrison-Lab/rpt`; the point here is the method,
  and the list is a snapshot of what that specific run found.)

**A wall of access failures is not evidence that something cannot be
investigated.** In the same work, `get_check_run` returned `301`, the
MCP tools refused the new owner as out of scope, and the agent proxy
returned `403` for `api.github.com` -- three failures in a row, after which
a plain public `https://github.com/...` URL answered the question
immediately. Exhausting the authenticated routes is a reason to try an
unauthenticated one, not a reason to report the question as unanswerable.
The same principle already appears above for reading files out of
repositories this session is not scoped to.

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

## Code review guidelines

When reviewing a pull request (e.g. via `/review`, `/code-review`, or as a Claude
PR bot), evaluate the diff against **all** of the following, in addition to
correctness:

### 1. The SERG lab manual

The [UCD-SERG lab manual](https://ucd-serg.github.io/lab-manual/) is the lab's
authority on coding conventions. Hold changes to its standards, especially:

- [Coding style](https://ucd-serg.github.io/lab-manual/coding-style.html) --
  object naming, line breaks/formatting, function documentation, comments,
  message/communication style, and Quarto code-reference conventions (backticked
  `pkg::fn()`, markdown package links -- no raw HTML in `.qmd`).
- [Coding practices](https://ucd-serg.github.io/lab-manual/coding-practices.html) --
  function decomposition and length limits, testing requirements, the QA
  checklist, documentation, `{here}` for paths, and tidyverse idioms.
- [Code repositories](https://ucd-serg.github.io/lab-manual/code-repositories.html) --
  repository organization and version-control practices.

The manual defers to the [tidyverse style guide](https://style.tidyverse.org/)
for R; prefer tidyverse idioms and the native `|>` pipe.

### 2. d-morrison's review priorities

Above all, code should be **highly modular and idiomatic**:

- **Modular / decomposed.** Favor small, single-purpose functions over long
  monolithic blocks. Flag duplicated logic (DRY), functions that do too much,
  deep nesting, and steps that should be extracted and named. In workflows and
  composite actions, factor shared logic into reusable units rather than copying
  it between files.
- **Idiomatic.** Code should read like the surrounding code and like the
  ecosystem's conventions -- idiomatic R (tidyverse), idiomatic YAML/GitHub
  Actions, idiomatic shell. Prefer the standard, well-known way over a clever or
  bespoke one. Match existing naming, structure, and formatting in the file.
- Keep these front-of-mind: surface modularity and idiom issues even when the
  code is otherwise correct.

Be specific and cite the relevant manual section or principle when raising a
point. Distinguish blocking issues from optional suggestions.

### 3. Challenge ambiguous phrasing and terminology

Flag ambiguous terms and phrasing rather than accepting a plausible-sounding
reading -- a name that could mean more than one thing, a claim that cites a
value or construct without confirming it exists in the actual code. This is a
global standing rule from the
[`Morrison-Lab/ai-config`](https://github.com/Morrison-Lab/ai-config) corpus.
Ambiguity accepted at face value is how a factually wrong claim (e.g.
documentation citing a nonexistent enum value) slips through review
unchallenged.

### 4. Fact-check prose against domain knowledge and external sources

When a diff touches prose (`README.md`, `CHANGELOG.md`, `website/`, action
descriptions), assess the accuracy and clarity of its claims -- check each
against domain knowledge and, where checkable, an external source (the
referenced tool's own docs, a linked spec) -- and check any document-internal
reasoning the prose makes (e.g. a justification for why a workflow does
something a particular way). Also check that every factual claim is
*defended*, separately from whether it's accurate: it needs either
reasoning in the surrounding text or a citation, and a bare assertion with
neither is a finding even when it turns out to be true. State which claims
are inaccurate or undefended, cite the specific source checked for each
judgment, and proactively suggest additional citations where they'd help.
This is a global standing rule from the
[`Morrison-Lab/ai-config`](https://github.com/Morrison-Lab/ai-config) corpus
(`shared/writing/fact-check-prose.md`).

### 5. Check for AI-generated prose tells

When a diff touches prose (`README.md`, `CHANGELOG.md`, `website/`, action
descriptions), scan it for the telltale signs of AI/LLM authorship --
overused vocabulary (delve, leverage, robust, seamless, tapestry,
testament…), the "it's not just X, it's Y" antithesis, mechanical
rule-of-three lists, hedging stacks, signposting filler, em-dash overuse,
bold-leading bullets, emoji headers, and promotional register. Flag each
tell found with its location and a de-slopped suggested revision -- weigh
clustering, not an isolated instance. This is a global standing rule from
the [`Morrison-Lab/ai-config`](https://github.com/Morrison-Lab/ai-config) corpus
(`shared/writing/ai-tells.md`).

### 6. Hyperlink technical terms/results; no forward references

When a diff touches prose that defines technical terms or named results via
Quarto's theorem-like crossref divs (`::: {#def-...}`, `{#thm-...}`,
`{#lem-...}`, `{#cor-...}`, `{#prp-...}`, `{#cnj-...}`, `{#exm-...}`,
`{#exr-...}`), check that every mention of a term or result links to the
div that defines it, and that the div appears *before* its first mention in
reading order -- a link to a definition the reader hasn't reached yet is a
forward reference. This scope is per rendered file: cross-chapter ordering
in a multi-file Quarto book is out of scope, check it manually. This is a
global standing rule from the
[`Morrison-Lab/ai-config`](https://github.com/Morrison-Lab/ai-config) corpus
(`shared/writing/definition-crossrefs.md`).

The same problem also shows up as plain-text signposting -- "as discussed
below", "in the following section", "we'll cover this later" -- pointing at
content the reader hasn't reached yet, in *any* prose, not just documents
with crossref divs. Flag these too: confirm each hit is a genuine reference
(not an idiom like "values below the threshold") and that the target really
comes later, then suggest reordering the content earlier or rewording the
pointer into a working link. This is a global standing rule from the
[`Morrison-Lab/ai-config`](https://github.com/Morrison-Lab/ai-config) corpus
(`shared/writing/forward-references.md`, added in
[ai-config#507](https://github.com/Morrison-Lab/ai-config/pull/507)), with a
dedicated `fix-forward-references` (`ffr`) skill there that applies
the fix directly rather than only flagging it in review.

### 7. Suggest semantic line breaks in prose

When a diff touches prose (`README.md`, `CHANGELOG.md`, `website/`, action
descriptions), check that lines break at clause/sentence boundaries (roughly
60-80 characters) instead of reflowing into long unbroken lines -- a semantic
break keeps a diff scoped to the changed sentence. Raise violations as a
suggestion, not a blocking requirement, and don't re-raise it if the author
declines. This is a global standing rule from the
[`Morrison-Lab/ai-config`](https://github.com/Morrison-Lab/ai-config) corpus
(`shared/writing/semantic-line-breaks.md`).

### 8. Check code and math for strategic and tactical correctness

Beyond style, check whether the diff's code -- and any math or statistics
embedded in it -- is *right*, not just correctly styled:

- **Strategic correctness.** Is this the right algorithm or design for the
  problem? A clean implementation of the wrong approach (wrong data
  structure for the scale, a statistical method whose assumptions don't
  hold for this data, a concurrency strategy prone to races) is still
  wrong.
- **Tactical correctness.** Given the chosen approach, does the code
  correctly execute it -- no off-by-one errors, sign errors, wrong
  comparison operators, mis-transcribed formulas, unit/dimension
  mismatches, or numerical instability.
- **Math/stats in code.** Verify a formula, statistical test, or model
  against its source (a paper, a spec, a package's reference
  implementation) with the same rigor that item 4 applies to a derivation
  in prose.

Distinguish a strategic finding (needs a different approach) from a
tactical one (needs a correction within the existing approach) -- the fix
differs. This is a global standing rule from the
[`Morrison-Lab/ai-config`](https://github.com/Morrison-Lab/ai-config) corpus
(`shared/coding/fact-check-code-logic.md`, added in
[ai-config#455](https://github.com/Morrison-Lab/ai-config/pull/455)).

### 9. Challenge unnecessary complexity

When reviewing prose, math, or code, check whether it is more complex than
the problem requires --
not just whether it's correct or clear. Flag

needlessly convoluted control flow, abstraction layers that add
indirection without earning it, an overcomplicated derivation or an
unnecessarily general result when a simpler equivalent exists, and prose
that restates a point through more clauses or jargon than a plain rewrite
needs. For each finding, propose the concrete simplification rather than
just naming the complexity, and confirm it doesn't drop a feature, an edge
case, or a meaning the original carried. This is a global standing rule
from the [`Morrison-Lab/ai-config`](https://github.com/Morrison-Lab/ai-config)
corpus (`shared/workflow/challenge-unnecessary-complexity.md`).

### 10. Question redundant content

When a diff touches prose, math, or code, check for content that could be
consolidated without losing completeness or generality -- a claim or
explanation restated in two places, a formula re-derived as a special case
the general form already covers, duplicated logic across functions/files.
Flag it only when nothing would be lost by merging; genuinely distinct
content that merely looks similar should stay separate. This is a global
standing rule from the
[`Morrison-Lab/ai-config`](https://github.com/Morrison-Lab/ai-config) corpus
(`shared/workflow/challenge-redundant-content.md`).

### 11. Write and recommend tidy, concise code

Beyond style-guide compliance, check whether the diff's code is genuinely
tidy -- no leftover debug output, no dead branches, no function doing three
unrelated things at once. In R code specifically, flag verbose base R or
`{rlang}` constructs where a concise tidyverse equivalent (`dplyr`, `purrr`,
the `{{ }}` embrace) does the same job more clearly, unless the tidyverse
form would pull in a heavy dependency for a one-liner, the surrounding file
is consistently base-R, or a hot loop needs base R's performance. This is a
global standing rule from the
[`Morrison-Lab/ai-config`](https://github.com/Morrison-Lab/ai-config) corpus
(`shared/coding/tidy-code.md`).

### 12. Reuse function documentation and argument lists

Flag R code that copy-pastes a `@param` description or a prose section
between roxygen blocks instead of using
[roxygen2's tag-reuse tags](https://roxygen2.r-lib.org/reference/tags-reuse.html)
(`@inheritParams`, `@inheritDotParams`, `@inheritSection`) -- reused docs stay
in sync when the source function's docs change; copy-pasted docs silently
drift. Also flag a wrapper function that manually re-declares and relays
arguments it never touches itself instead of forwarding
[`...`](https://adv-r.hadley.nz/functions.html?q=dot-dot#fun-dot-dot-dot)
straight to the subfunction (documented via `@inheritDotParams`). This is a
global standing rule from the
[`Morrison-Lab/ai-config`](https://github.com/Morrison-Lab/ai-config) corpus
(`shared/coding/reuse-docs-and-args.md`, added in
[ai-config#474](https://github.com/Morrison-Lab/ai-config/pull/474)).

### 13. Flag skipped steps in math derivations

When a diff touches a mathematical derivation (an algebraic manipulation, a
proof, a statistical argument), check that every step is shown -- no two or
more operations (distribution, cancellation, substitution, applying a named
identity or assumption) combined into a single displayed line. When a step is
missing, name the exact gap (the last line before the jump and the first line
after it), name the specific operation that closes it, and draft the missing
line(s) where feasible rather than only flagging "skipped steps" in general.
This is distinct from item 8's derivation-validity check (whether each
*stated* step follows correctly) -- this one catches a step that isn't
stated at all. This is a global standing rule from the
[`Morrison-Lab/ai-config`](https://github.com/Morrison-Lab/ai-config) corpus
(`shared/writing/math-derivation-steps.md`).

### 14. Don't reinvent the wheel

When a diff adds a new function or feature, check whether that
functionality has already been done -- in one of the lab's own repos
(the lab packages, this repo's reusable workflows and actions), or in a
trustworthy external source the code could depend on instead (base R,
[r-lib](https://github.com/r-lib),
[tidyverse](https://github.com/tidyverse), a focused, well-maintained
CRAN package, a vetted, well-maintained GitHub Actions marketplace
action -- SHA-pinned per `README.md`'s "Pinning third-party actions"
subsection). Flag a hand-rolled
equivalent of functionality that already exists: name the existing
implementation, and prefer depending on it --
or forking and/or contributing to it --
over re-building from scratch. Accept the custom
version when the existing option is genuinely unfit (wrong API,
unmaintained, license-incompatible, or a heavy dependency for a
one-liner), and ask for a note in the PR description or a code comment --
"checked existing options, nothing fit" --
when it's missing. This is a global standing rule from the

[`Morrison-Lab/ai-config`](https://github.com/Morrison-Lab/ai-config) corpus
(`shared/coding/prefer-packaged-functions.md` states the R-function
case); its umbrella statement lives at
`shared/principles/dont-reinvent-wheel.md` there, added in
[ai-config#603](https://github.com/Morrison-Lab/ai-config/pull/603).

<!-- ai-config:begin (managed by Morrison-Lab/ai-config scripts/wire-repo-config.py) -->
## Cross-project agent rules (ai-config)

This repository follows the maintainer's cross-project agent rules in
[Morrison-Lab/ai-config](https://github.com/Morrison-Lab/ai-config).
If your harness has not already loaded them (Claude Code loads them through
the ai-config plugin), read
[AGENTS.md](https://github.com/Morrison-Lab/ai-config/blob/main/AGENTS.md)
before starting work, and follow it alongside this file.
This file's own instructions add to those rules, and win only where they are
more specific.
<!-- ai-config:end -->
