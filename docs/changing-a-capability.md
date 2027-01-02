# Changing a capability

When editing a consumer-facing capability, change the composite (`<name>/action.yml`,
plus its helper script if one exists) and keep the wrapping reusable workflow and its
`examples/<name>.yml` stub in sync. Internal-only composites (like `open-sync-pr`)
have no wrapper or example stub to update. New `.github/workflows/` changes are
exercised by the `_selftest*.yml` files; because brand-new actions aren't at the `@v1` tag
yet, the selftest runs them via the local `./<name>` ref until release.

**A check that blocks gains a new way to fail only behind an input that is off by default,
or after someone has read every caller's files.**
`v3` slides by itself, so the new failure reaches every caller soon after the merge.
For example, `check-bibliography-dois` reports a repeated key as a warning
until a caller sets `fail-on-repeated-keys` (gha#3253).
A new warning still stops a caller whose annotation gate counts warnings,
so read those callers' files too, and say so in the changelog (gha#3329).

**Before you add a warning's text to `default-allow` in `annotation-gate/action.yml`,
read the source of the action that prints it, and list every cause that prints that text.**
Read the version that runs, which can be an older one that another action pins.
Before v6.1.0, `actions/cache/save` prints "Cache save failed." when two jobs save one key, which is harmless,
but also when the path is missing or the cache is too large, which a caller should see (gha#3406).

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

**Before you push a migration, run each `with:` value that isn't the default
through the script that reads it, on the consumer's own files.**
The linters and a read of the inputs table accept a value that the script refuses.
In [rpt#242](https://github.com/Morrison-Lab/rpt/pull/242), two reviewers passed
`version-dropdown-title-template: Versions`,
and the first live build stopped, because the label must contain `{version}`.

**When a caller moves to a newer tag, compare the called workflow's `permissions:` there with the caller's grant.**
Fetch the tag first, since a local copy can be old.
`check-news` at `v3` also needs `issues: read` and `pull-requests: read`,
which a caller written for `v1` does not grant, so its first run stops at startup (gha#1859).
Read the workflow at the old tag too before you write which permissions are new.

**A new composite action cannot gain its first `@v2` caller in the same PR
that introduces it, and whether that bites depends on whether the caller is
dogfooded here.** A `uses:` ref is resolved when the job is *prepared*, before
any step runs and before any step-level `if:` is evaluated, so a reference to
`Morrison-Lab/gha/.github/actions/<new-action>@v2` fails the whole job with
`Can't find 'action.yml' ... @v2` until `@v2` is advanced past the merge --
even when the step is gated on `failure()` and would never have run.

[The `build-reviewer-args` notes](../.github/actions/build-reviewer-args/NOTES.md) record the same
bootstrapping gap, and treat it as a coverage limitation: that workflow's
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
its own doc sync beyond the workflow file itself, or the input
is invisible to a consumer reading the docs:
**`website/reference/<name>.qmd`**'s Inputs table, plus a commented usage
line in its `## Example` block.

`website/workflows.qmd`'s table is generated from the workflow's own
`workflow_call` inputs at render time, so it needs no edit (gha#1862).
Grep the repo for the workflow's filename (e.g. `claude-code-review.yml`)
rather than assuming one page is all that names the input.
Caught across four review rounds on gha#161 -- the fix for round 2's finding (missing composite) surfaced round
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

**A bash loop that reads a NUL-separated list of paths starts with `while LC_ALL=C IFS= read -r -d '' path`.**
In a UTF-8 locale, `read` without `LC_ALL=C` loses the entry after one that ends in part of a UTF-8 character,
such as a Latin-1 `é` (gha#2928).
A loop that reads one path per line has the same fault and needs `LC_ALL=C` too.
A loop whose entries all have a fixed ending, such as `*.json`, cannot meet it, and `mapfile` keeps every entry.
Test such a loop with two names that end in `$'\xe9'`, since the order of a listing can vary.

**Before a job gets a step that waits, list the concurrency groups that the job holds and what it has checked out.**
Every job that shares the group waits too, and a second one that arrives cancels the first one waiting.
A branch checked out before the wait can be out of date after it, and then a plain push is rejected.
A job of its own for the wait, which the working job `needs`, avoids both (gha#3414).

**When a push to `gh-pages` is rejected, make the change again on the new tip instead of rebasing it.**
Previews are near copies of each other, so git reads one removed and another added as a rename,
and the rebase stops with a conflict (gha#3414).

**A download that must never fail the job also catches `http.client.HTTPException`, and checks the types inside the JSON.**
With `urllib`, a body that is cut off raises `IncompleteRead`, which is not an `OSError` (gha#3398).
Run each failure before the docs say that it prints a warning:
a missing page, bad JSON, and no network, once for each kind of input.
A reviewer found cases that printed nothing (gha#3402).
