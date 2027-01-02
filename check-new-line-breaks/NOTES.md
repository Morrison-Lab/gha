# Notes: `check-new-line-breaks`

## Design

- `check-new-line-breaks/` is one of the per-capability composite-action directories at the repo root,
  each with an `action.yml` and, for R/Python capabilities, a language-specific helper
  script (`check-bibliography-dois/` and `check-extra/` use R).
  This one is Python (it imports
  `check-common/diffscope.py` for its git calls, path decoding, and
  path-ignore helpers, so a copy of the script needs that directory beside it;
  it keeps its own diff parser, which counts deleted lines as a multiset for
  the moved-content exemption, and its own boolean flag reader, which warns
  on a value other than `true` or `false`;
  `check-new-line-breaks` mirrors `check-phi`'s diff-scoped-by-`base-ref` pattern, but skips the check
  entirely rather than falling back to a whole-tree scan when the diff can't
  be computed, since a whole-tree scan here would reflag a corpus's
  pre-existing long-line drift, which is exactly what the diff-scoping
  exists to avoid; since gha#684 an added line whose text was also
  deleted in the same diff is exempted as moved-not-new, so a file split
  does not reflag relocated content either).
  The comparison leaves out the indent, a larger one included,
  since the indent changes nothing about how many sentences a line packs (gha#3175).

## Tests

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
reusable-workflow chain" precedent `phi` uses.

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
Following the process this repo's notes recommend is what erased the evidence for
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
`_MIDDLE_INITIAL_RE` protects the initial in a person's name, as in `Robert C. Martin` (gha#3445).
Most single capitals before a capitalized word are real sentence ends:
on 2027-01-01, `main` of 21 lab repositories held 78 different triples of the word before, the letter, and the word after,
such as `to`, `Y.`, and `Arrows` in `from A to Y. Arrows run`, and 10 were names.
So the rule asks for a capitalized word before the initial,
and leaves out the words that take a letter as a label (`Type A. Type B`) and the common sentence openers.
A name with one of those words still false-splits (`Robert C. Given`), and so does one that opens with its initial (`J. Smith`) or has an accented letter beside it.
`Morrison-Lab/ai-config`'s `scripts/semantic-line-breaks.py`, the reformatter this check is the detector half of,
splits sentences with a vendored copy of this script.
So a fix here needs no port there, only a run of its `scripts/sync-nlb-checker.py`.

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
