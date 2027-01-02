# Notes: `check-diff-scoped.sh`

## Tests

`.github/workflows/scripts/tests/run-check-diff-scoped-tests.sh` covers
`check-diff-scoped.sh`, the contributor-facing wrapper that runs this repo's
diff-scoped checks over committed content (gha#740).
CI runs it as the `diff-scoped-guard` job in `_selftest.yml`.

**It exists because three checks here share one silent failure, and the
warning prose about it was not enough.**
`check-new-line-breaks`, `check-phi` and `check-typos` all read the commit
graph, so none of them sees a staged or untracked file -- and each then prints
no findings over content it never examined.
The gha#544 paragraph in `check-new-line-breaks/NOTES.md` -- "Running that check locally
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

**`check-phi` runs here with the settings of CI's `phi` job (gha#3400).**
The wrapper used to run it with its default detectors,
so a made-up address in a test passed here and failed in CI, which also looks for addresses and phone numbers.
Its list of skipped folders had fallen behind CI's list too.
`test_check_diff_scoped_phi_settings.py` fails when either list differs from the `phi` job's.

**`lint-qmd` runs here too, on the `.qmd` files the branch changes
(gha#2882).**
CI's `lint-qmd` job lints every tracked `.qmd` with markdownlint, MD013 at
80 columns, and the wrapper used to leave it to CI, so an author learned of a
long line only from a red run.
It is a whole-file lint rather than a diff-scoped one, and `main` is already
clean under CI, so the changed files are the only ones that can newly fail.
With no `.qmd` changed it passes without needing node at all.
Otherwise it needs node and `npm install` in `lint-qmd/`, and without them it
is unavailable (exit 3), like `check-typos` without its binary.

**The content checks run here too, through `content-checks/run-caller-checks.py` (gha#3440).**
CI's selftest workflows run over 100 checks on a pull request's own diff, and the wrapper knew only a few of them,
so a sentence on a reference page passed here and failed in CI on gha#3434.
The runner reads the list from those workflows: each step that runs `./check-<name>`
with `github.event_name == 'pull_request'` in its `base-ref`.
A step that tests a fixture has another `base-ref`, so it is left out.
`check-ai-tells` has a literal `HEAD^1` there, so it is left out too, and CI only warns on it.
On a pass, the wrapper prints the warnings, the count, and the calls that the runner cannot run, such as `lint-markdown`, which can still fail in CI.
It leaves out the checks that skip for want of `latex-macros` or a config file, since CI skips them too.
Over the seven commits before 2027-01-01's last merge, each of which had passed CI, no check failed, and a run took about 10 seconds.
It needs PyYAML, and without it the step is unavailable (exit 3).

36 assertions across 23 cases (gha#2882 added cases 17 to 20 and one
assertion to case 16, and gha#3440 added cases 21 to 23).
Four mutations of the `lint-qmd` step each turn a named case red, measured
by running the suite against a mutated copy through `SCRIPT=`:

- dropping the `*.qmd` filter fails cases 16 and 17;
- dropping the absent-script skip fails case 18;
- dropping the missing-packages skip fails case 20;
- dropping `status=1` on a lint error fails case 19.

Nine mutations of the older guards are confirmed to turn a named case red: dropping the dirty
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
coverage -- and note that this is the opposite reading from the misaimed
mutations [the `run-review-guard` notes](../../.github/actions/run-review-guard/NOTES.md) record, so the two are told apart by whether a second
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
The references in the `assemble-news` and `check-merge-drops` notes are about a checker scanning a file, where the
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
That is this repo's own misaimed-mutation lesson, committed against the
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
