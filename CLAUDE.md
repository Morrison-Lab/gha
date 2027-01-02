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

## Where the notes live

This file loads into every session, so it holds only what every session needs.
Everything else is one read away:

- **Before you change a capability, read its `NOTES.md`.**
  `check-foo/NOTES.md` and `.github/actions/foo/NOTES.md` hold that directory's design decisions and what its tests pin.
  A directory without one may be covered by a related capability's file: run `git grep <name> -- '*NOTES.md' docs`.
- Notes on a script or workflow with no directory of its own are in `docs/notes/`, listed under [Tests](#tests).
- Lessons from past incidents are in `docs/lessons/`, listed under [Lessons](#lessons).
- Long procedures are in `docs/`: [the tag slide](docs/tag-slide.md),
  [adding a check](docs/adding-a-check.md), and [changing a capability](docs/changing-a-capability.md).

Write a new note in the file it belongs to, never here.
Add a line here only for a rule every session needs, or for the pointer to a new file under `docs/`.
`audit_agent_context.py` fails CI when this file passes 40,000 characters,
when a file under `docs/` has no link from here,
and when a relative link in this file or the notes names a missing file (gha#1861).

## Standing tag-slide policy

- **Any agent that finishes a gha PR slides this repo's major tag without asking, once the gates pass.**
  Ezra, 2026-11-20: "never ask me before sliding an infra tag; always just do it"
  ([ai-config#6052](https://github.com/Morrison-Lab/ai-config/issues/6052)).
  A failing gate is a hold to report, not a question.
  The one exception is a wider permission: ask Ezra each time before one ships, as `docs/tag-slide.md` says.
- **The slide also runs by itself** when a selftest workflow finishes on `main`, and twice an hour (gha#2292).
  It slides only a fully green `main`.
- **Label a PR `hold-slide` before merging it** when its change should wait for callers, such as a widened `permissions:` block,
  or when an independent review of it is still pending.
  Remove the label when the wait is over.
- **Before a slide by hand, read [`docs/tag-slide.md`](docs/tag-slide.md)**, which has the commands.
  Its gates are:
  every check run on the exact commit is green or skipped,
  no independent review of the commits is pending,
  and `audit_callee_permissions.py` finds no added or widened permission since the tagged commit.
  Dispatch `slide-major-tag.yml` with the commit you checked as `expected_sha`.
- **Verify the slide from the remote, never a local tag**, then report the old SHA, the new SHA, and the merged PRs the tag now carries.
  A slide is effectively one-way.
- **Don't:** read this as covering a release or version bump, another repository, or a commit whose checks you have not read.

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

Central, reusable GitHub Actions for the R-package and Quarto repositories
of `Morrison-Lab` and its collaborators, such as `UCD-SERG` (see [`README.md`](README.md)).
Each capability ships as a
composite action plus a `workflow_call` reusable workflow.
Consumers pin each capability at the major tag its own `examples/<name>.yml` stub names.
No file here keeps a list of the capabilities at each tag:
`gen_capability_lists.py` writes those lists when the website renders (gha#1862),
and `website/versioning.qmd` shows them.
`@v1` was frozen at the pre-`2.0.0` snapshot and has picked up no fixes since.
`v2` last moved on 2026-11-11 and only `v3` moves now, so a stub that shows an input added since then pins `@v3`;
`audit_capability_versioning_docs.py` fails a stub or reference page that shows an input its frozen tag lacks (gha#2367).

### Adding a new check

First see whether the rule passes [the bar for a new check](docs/adding-a-check.md#decide-whether-to-build-it).
Reviewers: ask for the evidence when a pull request adds a check.
Create a new diff-scoped check with [`scripts/new-check/new-check.py`](scripts/new-check/new-check.py), and write its rule and examples at each `TODO(new-check)` mark.
The script writes the composite action, check script, tests, reusable workflow, example stub, reference page, changelog fragment, and selftest job.
A check that it creates reads one line at a time.
For a rule about a whole div or section, also read `check-exm-figures` or `check-tree-lists`.
The website's lists of checks, its catalog table, and its sidebar come from those files at render time (gha#1862),
so a new check edits no list by hand.
Two of its pieces have rules of their own:

- the `changelog.d/` fragment, which follows `changelog.d/README.md`;
- the selftest job.
  A new content check's job goes in `.github/workflows/_selftest-content-checks-2.yml`,
  since `_selftest-content-checks.yml` is nearly at GitHub's 500 KB workflow file limit (gha#2891).
  GitHub starts no job of a file over the limit, and the pull request still looks green (gha#1863).
  `audit_workflow_size.py` fails a file over the limit, from the small `_selftest-workflow-size.yml`, since a file over the limit cannot report itself;
  when one fills up, start the next file and list its name in `slide-major-tag.yml`.

A check script must run on Python 3.9, which the CSE cluster uses.
`_selftest-python-3.9.yml` imports each one there,
since [an atomic group once failed every lds pull request](https://github.com/Morrison-Lab/gha/pull/3083).

- **Do:** import `annotations` from `__future__` when an annotation uses `X | None`,
  and write an atomic group as `(?=(?P<name>...))(?P=name)`.
- **Don't:** use `(?>...)`, `*+`, `match` statements, or `X | None` outside an annotation.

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

[`docs/adding-a-check.md`](docs/adding-a-check.md) has the rest:
the wiring issue and caller PRs, why a check ships in one PR, and the local commands to run before the first push.
Read it before you start.

### Layout

- `<name>/` at the repo root: one composite action per capability, with its `action.yml`, helper script, `tests/`, and usually a `NOTES.md`.
- `check-common/`: the shared diff-scoping and Markdown-masking helpers that the checks load.
  Fix a diff-scoping bug there, once.
- `content-checks/`: runs every bundled content check from one caller.
- `condor-batch/`: sends a job's steps to the WWU CS clusters.
- `.github/workflows/`: the `workflow_call` workflows that wrap the composites, plus this repo's own callers and selftests
  ([notes](docs/notes/workflows.md)).
- `.github/workflows/scripts/`: the scripts and audits those workflows run, with tests in `tests/`.
- `.github/actions/<name>/`: small internal composites, most with a `NOTES.md`.
- `conductor/`: Markdown templates and archived plans for agent work tracking ([notes](conductor/NOTES.md)).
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

Before changing a consumer-facing capability, read [`docs/changing-a-capability.md`](docs/changing-a-capability.md).
Its rules in brief:

- Keep the composite, its reusable workflow, and its `examples/` stub in sync.
- Compare a bespoke workflow with its replacement step by step before migrating it.
- A new composite action cannot gain its first tag-pinned caller in the PR that adds it, when this repo runs that caller on every PR (the bootstrapping gap).
- A new `workflow_call` input also needs `README.md`'s table row and the reference page.
- Before claiming a sweep is complete, search the whole repo for the string, not only the files in the diff.
- Widening a job's `if:` gate needs an audit of later steps, caller stubs, and sibling conditionals.

### Tests

A capability's `NOTES.md` can have a Tests section: how to run its tests, which cases to keep, and what CI adds.
CI runs them from the `_selftest*.yml` files in `.github/workflows/`.
Four of them, such as `_selftest-site-renders.yml`, run on a pull request only when it changes a file in their `paths:`
([notes](docs/notes/workflow-audits.md#selftests-with-a-paths-filter)).
Notes for what has no directory of its own:

- [`check-diff-scoped.sh`](docs/notes/check-diff-scoped.md), the pre-push wrapper for the diff-scoped checks
- [`claude-code-review.yml`](docs/notes/claude-code-review.md): the credential split, the payload, and review delivery;
  its review-execution guard is in [`run-review-guard`](.github/actions/run-review-guard/NOTES.md)
- [`claude.yml`](docs/notes/claude.md): the mention filter and markup stripping
- [`r-cmd-check.yml`](docs/notes/r-cmd-check.md) and [`version-check.yml`](docs/notes/version-check.md)
- [the workflow audits](docs/notes/workflow-audits.md): `audit_*.py`

Rules that hold for every suite:

- **The diff-scoped checks read commits, not the working tree.**
  Commit first, then run `bash .github/workflows/scripts/check-diff-scoped.sh origin/main` before a push.
- **Prove each guard with a mutation**: break the code, see the named test fail, and restore it.
  Say which case a mutation should break before you run it, since a mutation of a branch no test takes proves nothing.
- **Re-run the full mutation sweep after a fix for a review finding**, not only the case the finding named.
- **Build a negative case so the code succeeds when the thing under test is removed.**
  A test for one redaction pattern must be reachable by only that pattern.
- **A selftest step that sets no `fail:` proves only that the action runs**, not that an input reached the script.

**Generate selftest fixtures at runtime; don't commit them.** A fixture
committed under a composite's `tests/` dir (e.g. a minimal R package for
`test-coverage`) gets swept into OTHER selftest jobs' repo-wide scans: the
`bib` job's dependency resolution tries to treat it as a real package, and the
`phi` job's PHI scanner flags any synthetic identifier in it (a fake
maintainer email, etc.). Generate the fixture in a small script
(`test-coverage/tests/make-fixture.sh` is the pattern) that the `coverage`
selftest job runs before invoking the composite, instead of committing R
package source files (gha#148).

## Lessons

Read the linked lesson before work of its kind.

- [GitHub access in remote / web sessions](docs/lessons/remote-sessions.md):
  use the MCP tools or `gh api`, and the repository owner the session was scoped with.
- [Review verdicts](docs/lessons/review-verdicts.md):
  - A canceled review skips require-review and require-clean-verdict gracefully (gha#585, gha#767).
  - `require-clean-verdict`: Opt-in server-side verdict gate (gha#767).
  - Green `require-review` is not fully clean - read the review comment body.
- [Review dispatch](docs/lessons/review-dispatch.md):
  - Updating a Dependabot PR's branch is what makes it reviewable.
  - `claude.yml` has four review-dispatch sites, and one is not the composite.
  - `dispatch-review.sh` targets the default branch in two cases, and skips review dispatch in two (gha#921).
- [Testing before a merge](docs/lessons/testing-before-merge.md):
  - A PR fixing claude-code-review.yml (or claude.yml) itself can't self-verify before merge.
  - Re-running *failed jobs* cannot verify a tag slide.
  - Test changes against a template repo before declaring ready to merge.
- [Workflow pushes](docs/lessons/workflow-pushes.md):
  - A push touching `.github/workflows/` can fail even though `WORKFLOW_TOKEN` is wired correctly in code.
  - GitHub suppresses pull_request workflow runs for conflicting PRs (gha#859).
- [Prompts and permissions](docs/lessons/prompts-and-permissions.md):
  A prompt instruction is a request; a permission rule is a constraint.
- [Workflows that run a pull request's code](docs/lessons/untrusted-code.md):
  split the job, and distrust every artifact, output, and patch that crosses over.
- [Release-host outages](docs/lessons/release-host-outages.md):
  A sustained release-host outage needs a cache, not a retry.
- [Verification](docs/lessons/verification.md):
  - Never just theorize -- investigate empirically.
  - Check a claim against the artifact it is about, not an adjacent one.
  - A verification instrument that a duplicate key silently passes is not verifying anything.
  - A new content check must catch the example that motivated it.
  - Enumerate the population before closing a rollout issue.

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
