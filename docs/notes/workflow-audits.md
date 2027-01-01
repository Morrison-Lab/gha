# Notes: workflow audits

## Tests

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

`audit_apt_mirror.py` (gha#3322) runs in the same job, over the workflows and every `action.yml`.
apt leaves a mirror only when it fails, not when it is slow,
so `scripts/pick-apt-mirror.sh` runs before `apt-get install`, `playwright install --with-deps`, and `r-lib/actions/setup-r`,
in the same script or an earlier step.
A reusable workflow has no copy of the script, so it calls the `install-packages` action for a caller's `apt-packages`, or a composite action that runs the mirror check first.
It installs R through the `setup-r` action, which also runs the mirror check.
Reviewers: the audit does not compare the two steps' `if:` conditions, so check that the mirror check runs whenever the install does.

`audit_sparse_checkout.py` (gha#3332) runs in the same job.
Some workflows check out a few folders of this repository into `_gha` and run a check from there.
The audit fails when the `sparse-checkout` list lacks the check's own folder,
or a sibling folder that the check's `action.yml`, `.mjs`, or `.py` files read.
The selftests cannot show that, because they run each check from a full checkout.
Reviewers: the audit knows one spelling of the path for each file type, which its header lists, so check any other spelling by hand.

`audit_claude_action_token.py` (gha#3389) runs in the same job.
It fails when a workflow step runs `claude-code-action` with no `github_token`, in a job without `id-token: write`.
The action then asks for an OIDC token, which the job may not have, and stops:
every weekly opposition research run failed that way from September to December 2026.
It also fails a `model` input, which the action does not have.
Reviewers: the audit does not read composite actions, so check that their caller passes a token.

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
`git checkout --` afterwards, per this repo's own misaimed-mutation rule.
Two misaimed mutations turned up along the way, and both read as an absent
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
to find round 1's gaps was keyed to the `.yml` spelling, and `CLAUDE.md`'s own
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
`lint-checkout-tokens` uses.
This audit run against the live tree at PR time found four capabilities
(`ai-code-review.yml`, `antigravity-code-review.yml`, `gemini.yml`,
`gemini-code-review.yml`) missing from README's main `## Versioning`
paragraph -- present in `website/workflows.qmd`'s equivalent, so the drift
had already happened silently -- plus `small-model-agent.yml` missing from
the `### Pinning third-party actions` subsection; both are fixed in the
same PR.

The hand-kept lists are gone since gha#1862:
`website/versioning.qmd` inserts lists that `gen_capability_lists.py` writes from the stubs at render time,
and `README.md` and `CLAUDE.md` link to that page or name the generator.
`REGIONS` therefore holds one region, on `website/versioning.qmd`,
and the script's job is now to check that the page inserts a list for every tag that a stub names.

`.github/workflows/scripts/audit_agent_context.py` (gha#1861) keeps `CLAUDE.md` under 40,000 characters and the notes moved out of it reachable.
The `agent-context` job in `_selftest.yml` runs its unit tests, then the audit on this repository.
It reads inline links and reference definitions outside code and HTML comments,
and masks both with `check-common/mdmask.py`.
Its first version used one regex over the whole file,
which paired a stray run of three backticks in a `NOTES.md` with a later one and skipped the links between them.
`test_stray_backticks_hide_no_later_link` covers that case, so keep it.
Reviewers: the audit does not check that a link's `#anchor` exists,
so check a new anchor by hand.

## Selftests with a paths filter

Four files hold slow jobs that few pull requests need (gha#1863):

- `_selftest-site-renders.yml` renders sites with `preview` and `quarto-publish`, and runs their unit tests.
- `_selftest-r-packages.yml` installs R packages.
- `_selftest-page-checks.yml` opens or renders pages for `check-slide-overflow`, `check-equation-renders`, and `student-qmd`.
- `_selftest-runner-scripts.yml` tests the scripts of the self-hosted runners.

On a pull request they run only when it changes a file that their `paths:` names.
On `main` they always run, so the tag slide still waits for them.

`.github/workflows/scripts/audit_selftest_paths.py` fails when a filter misses a file that one of the jobs reads.
The `lint-checkout-tokens` job in `_selftest.yml` runs its unit tests, then the audit.
It follows each local action and each file that a job names by its path,
then does the same inside each script and action file it reaches.

- **What it cannot see:** the docstring lists the ways to name a file that it does not follow, such as a glob.
  Reviewers: when a job in one of these files gains a step or a script, check it for those.
- **Why the site renders list all of `scripts/**`:**
  `preview` and `quarto-publish` hand that whole directory to a step, which can call any script in it.
  So a change to a runner script there also starts the renders, which costs about nine minutes of job time
  ([a run on 2026-12-30](https://github.com/Morrison-Lab/gha/actions/runs/52867966650)) and hides nothing.
  The R package jobs name the few scripts they call.
- **What does not belong in `paths:`:** an action that a composite calls at `@v3`, such as `setup-r`.
  The job runs the tagged copy, so a pull request's own change to it is not tested there.
- **What must stay in `_selftest.yml`:**
  a job that reads the whole repository, and a check that branch protection requires.
  `condor-batch-tests` is slow but reads every workflow and action, and `publish-workflow` renders this repository's website.
  GitHub leaves the required check of a filtered-out workflow pending, and the pull request cannot merge
  ([GitHub's documentation](https://docs.github.com/en/pull-requests/collaborating-with-pull-requests/collaborating-on-repositories-with-code-quality-features/troubleshooting-required-status-checks#handling-skipped-but-required-checks)).
- `test_every_pattern_in_a_real_filter_is_needed` removes each pattern in turn and expects a finding.
  It proves that the audit reaches a file under each pattern, and that no pattern is spare.
