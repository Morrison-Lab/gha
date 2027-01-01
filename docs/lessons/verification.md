# Lessons: verification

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

## A new content check must catch the example that motivated it

When a rule comes with an example (Ezra's `exr-surface-stationary-points` for `check-visualization-figures`, `check-geometric-figures`, 2026-10-26),
the check's tests include that example verbatim, and the first whole-tree run must flag it.
A trigger written from the rule's wording alone missed its own example,
because the title said "Mark every zero-gradient point on a surface" and never "visualization".
If the check misses the example, the trigger is too narrow: broaden it, then sweep the whole tree and fix what it newly finds.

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
The same principle appears in [the remote-session lessons](remote-sessions.md) for reading files out of
repositories this session is not scoped to.

## One failure hides the next

After you fix the first failure of a workflow, read its later steps too, since no run has reached them yet.
Three more faults stood behind the missing token in `claude-manage-project.yml` (gha#3389).

## Count only the runs that did the work

A run that skips its work passes too, so "no failure since the fix" can count runs that never tried.
Before you compare a failure rate before and after a fix, leave out each run whose step was skipped or took a few seconds.
The OpenCode review's memory stops were counted this way: 21 of 151 reviews before the fix, and 0 of 149 after it (gha#3318).
