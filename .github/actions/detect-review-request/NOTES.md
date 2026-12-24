# Notes: `.github/actions/detect-review-request`

## Design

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
  and leaks the contents through, the same bug
  [the `check-new-line-breaks` notes](../../../check-new-line-breaks/NOTES.md) record for `strip_inline_markup`.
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

## Tests

`.github/workflows/scripts/tests/run-detect-review-request-tests.sh` exercises
`detect-review-request.sh` (see Design above) offline against a table of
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
As with `request-dependabot-review`, `claude.yml`'s own layer above the
composite is not covered -- it calls the action via `Morrison-Lab/gha/...@v2`,
which does not resolve until `@v2` is advanced past this capability's merge.
