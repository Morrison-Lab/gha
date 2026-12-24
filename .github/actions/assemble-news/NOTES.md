# Notes: `.github/actions/assemble-news`

## Tests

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
