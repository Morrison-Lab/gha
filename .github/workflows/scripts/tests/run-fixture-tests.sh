#!/usr/bin/env bash
# Exercises check-review-execution.sh's fail-check guard logic against canned
# execution-output fixtures, offline (no live Claude API call). Wired into
# _selftest.yml's `review-fail-check` job (#174).
#
# Usage: bash .github/workflows/scripts/tests/run-fixture-tests.sh
set -euo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
repo_root="$(cd "$script_dir/../../../.." && pwd)"
check_script="$repo_root/.github/workflows/scripts/check-review-execution.sh"
classify_script="$repo_root/.github/workflows/scripts/classify-review-verdict.sh"
fixtures_dir="$script_dir/fixtures"

# fixture file -> expected outcome:
#   pass      — check-review-execution.sh exits 0 and writes review_text_file
#   fail      — it exits non-zero, and does NOT write stub_review=true
#   fail-stub — it exits non-zero AND writes stub_review=true (gha#185's
#               retryable signature: real, non-empty text, no verdict, and a
#               LOW permission_denials_count — distinct from a hard SDK
#               error, genuinely empty output, or gha#198's textually
#               identical but high-denial-count pattern, none of which
#               claude-code-review.yml retries)
#   skip      — it exits 0 and writes quota_exhausted=true (graceful skip)
declare -A expected=(
  [structured-output-clean-cannot-override-rejection.json]=pass
  [structured-output-clean-cannot-override-retraction.json]=pass
  [structured-output-clean-agrees-with-prose.json]=pass
  [structured-output-overrides-prose-payload.json]=pass
  # gha#2998: the text ends in an open code fence, so readers that skip fenced
  # lines do not see the appended block. The text's own CLEAN block is replaced;
  # a text with no block of its own still reads clean, so the attempt fails.
  [structured-output-open-fence-after-payload.json]=pass
  [structured-output-open-fence-no-payload.json]=fail-stub
  [structured-output-stray-fence-rerun.json]=fail-stub
  [structured-output-no-new-commits-claim.json]=fail-stub
  [structured-output-malformed-ignored.json]=pass
  [structured-output-cannot-add-non-code.json]=pass
  [structured-output-superseded-non-code-not-relayed.json]=pass
  [structured-output-non-code-range-relayed.json]=pass
  [structured-output-non-code-range-mismatch-not-relayed.json]=pass
  [structured-output-keeps-prose-non-code.json]=pass
  [genuine-finished-review.json]=pass
  [stub-pr171-waiting-background-agents.json]=fail-stub
  [stub-pr171-remaining-review-agents.json]=fail-stub
  [stub-sparta590-scheduled-wakeup.json]=fail-stub
  [stub-sparta590-unnecessary-call.json]=fail-stub
  [stub-gha198-high-denial-count.json]=fail
  # gha#550: a fan-out stopped by the deliberate background-spawn deny
  # rules. The raw denial count (8) is over the threshold; the
  # starvation-relevant count is 0, so the retry must survive.
  [spawn-denials-only-retryable.json]=fail-stub
  # The same 8 intended denials beside 6 genuinely-starved calls, which
  # is what keeps the exclusion from blinding the gha#198 gate.
  [spawn-denials-plus-starved-calls.json]=fail
  # gha#551: a no-verdict run whose transcript carries EXECUTED background
  # Agent spawns (explicit run_in_background:true, no matching denial) must
  # NOT be retried -- `fail`, not `fail-stub`, is the assertion that
  # stub_review stays unwritten. Built from the real run-32347489886
  # artifact's shape (ai-config#1744).
  [stub-background-agents-executed.json]=fail
  # The same, with run_in_background OMITTED entirely: the parameter
  # defaults to true and an omitted parameter is exactly what the gha#550
  # deny rule cannot match, so the detector must test != false, not == true.
  [stub-background-agents-omitted-param.json]=fail
  # The discriminating negative: a SYNCHRONOUS fan-out (every spawn carries
  # run_in_background:false) that stubbed for an unrelated reason is the
  # gha#185 shape that genuinely recovers on retry sometimes -- it must stay
  # a retryable stub, or the new kind is a behaviour regression (the
  # over-matching caution in gha#551's own body).
  [stub-sync-agents-only.json]=fail-stub
  # The subtraction's own discriminator: both background spawns appear in
  # the transcript AND in permission_denials (what a real denied call looks
  # like post-gha#550), so none executed and the retry must survive. The
  # spawn-denials-only fixtures cannot catch a dropped subtraction, because
  # they carry no transcript tool_use blocks at all -- confirmed by mutation
  # (executed_bg_spawns=$bg_spawn_uses left every other fixture green).
  [stub-denied-bg-spawns-in-transcript.json]=fail-stub
  [empty-review-text.json]=fail
  [is-error-result.json]=fail
  # gha#391: is_error:true alongside subtype:"success" is a self-contradictory
  # result. When a genuine verdict was already posted, the review already did
  # its job and the check must not hide it (was `fail` before this fix).
  # is-error-success-with-verdict.json mirrors #984's/#985's logged
  # is_error/subtype pair (Group A -- verdict posted, check failed anyway,
  # both merged unread); is-error-success-no-verdict.json mirrors #986's
  # logged run numbers (Group B -- no verdict, real content). When no verdict
  # was posted, the anomaly gets no special treatment: still `fail`, and
  # deliberately NOT `fail-stub` -- retrying a result shape nobody has
  # evidence recovers is a separate decision this fix does not make (see
  # check-review-execution.sh's own comment at that check).
  [is-error-success-with-verdict.json]=pass
  [is-error-success-no-verdict.json]=fail
  # gha#561: turn-1 zero-cost execution failure with subtype:"success" is an
  # execution/runtime error, NOT quota exhaustion. Must fail as hard-error.
  [is-error-success-turn1-zerocost.json]=fail
  # gha#1005: an API 401 is a rejected credential. It fails rather than
  # skipping, because a re-run fails identically until the secret is rotated.
  [is-error-success-auth-401.json]=fail
  # gha#861: a jq runtime error in the span extraction filter must fail fast as
  # hard-error rather than discarding stderr and exiting 0 with an empty review.
  [span-jq-runtime-error.json]=fail
  # gha#446 review finding 1: permission_denials_count can be JSON null
  # (observed real evidence, not hypothetical -- see the null-denials comment
  # in check-review-execution.sh). A denied `gh pr comment`/`gh api ...
  # comments` attempt must not be trusted as a posted verdict just because
  # the denial count is unknown rather than a confirmed 0; both directions
  # (is_error:true+subtype:success, and the pre-existing is_error:false path)
  # must still `fail` rather than being fooled into `pass`/`fail-stub`.
  [is-error-success-denied-comment-null-denials.json]=fail
  [denied-comment-null-denials-not-trusted.json]=fail
  [quota-exhausted.json]=skip
  [quota-exhausted-with-message.json]=skip
  # gha#520: the same exhaustion reached part-way through a review instead of at
  # the door -- real turns, real cost, api_error_status:429. The zero-cost /
  # turn-1 branch cannot see it, so before the fix this fell through to the hard
  # is_error exit and reddened the check over an account condition. The
  # with-verdict variant pins the ordering against gha#391: a run that stated
  # its verdict and only then hit the limit already did its job, so it must
  # still `pass` rather than being swallowed as a skip.
  [quota-exhausted-midrun.json]=skip
  [quota-exhausted-midrun-with-verdict.json]=pass
  [verdict-label-format.json]=pass
  # gha#710: a review split across assistant blocks, each carrying a verdict
  # line -- the posted text must be the whole span, not the tail. The
  # must_contain needle is block A's analysis, which the pre-#710 last-block
  # extraction dropped.
  [verdict-split-across-blocks.json]=pass
  # gha#805: three complete drafts, each with a `### Verdict` heading. Only
  # the last is posted; the gha#710 span rule alone concatenates all three.
  [verdict-redrafted-thrice.json]=pass
  # gha#808 review: a later block that only QUOTES a verdict heading (in a
  # fence, and in a blockquote) is not a draft; the real review before it
  # must be posted, not dropped.
  [verdict-then-quoted-heading.json]=pass
  # gha#808 review round 1: a backtick fence containing a tilde line does not
  # close on the tilde; the heading after it is still fenced.
  [verdict-then-mismatched-fence.json]=pass
  # gha#808 review round 2: a same-character run followed by text is fence
  # content, not a closer.
  [verdict-then-trailing-text-closer.json]=pass
  # gha#808 review round 3: a heading quoted as INDENTED code is not a draft.
  [verdict-then-indented-heading.json]=pass
  # Copilot on gha#808: a tab-led backtick line is indented code, not a
  # fence, so the real heading after it is authored and the last draft wins.
  [verdict-redraft-after-tab-fence.json]=pass
  # Copilot on gha#808: a tab-led backtick line INSIDE a real fence is
  # content. A tab-admitting extractor reads it as the closer, counts the
  # fenced heading as authored, and drops the real review (the must_contain
  # needle); a tab-admitting awk counts two headings in the correct span.
  # One fixture, both halves.
  [verdict-then-tab-inside-fence.json]=pass
  # gha#850: a complete review followed by SHORT follow-ups that each carry an
  # authored `### Verdict` heading and cite the review "above". The
  # last-heading rule read them as redrafts and posted only the final one,
  # which is gha#710's dropped-analysis failure. Both the review and the
  # corrections must be posted.
  [verdict-then-appended-correction.json]=pass
  # gha#857 review, finding 3: the span rule falls back to the gha#710 start
  # ($vidx first) whenever no later block replaced the first authored heading.
  # That fallback and the kept-draft start coincide in every other fixture,
  # because their first verdict-bearing block IS their first authored heading,
  # so the guard separating the two was unexercised -- removing it turned
  # nothing red. Here a label-form verdict block precedes the review, so the
  # two starts differ and only the fallback keeps that block.
  [verdict-label-block-before-kept-draft.json]=pass
  # gha#857 review, finding 2: the cell the payload fixtures left uncovered.
  # Both blocks carry a payload, and the later one is 0.26 of the first, so
  # the payload cannot discriminate the pair and LENGTH decides -- reading it
  # as a correction and posting both. That is the documented keeping bias
  # rather than an accident, and the reason the payload is not used here is
  # in check-review-execution.sh: the review prompt tells every review to
  # append one, so a correction written to the same template has one too.
  # The verdict is still right when both are posted, because the classifier
  # reads the LAST payload marker and nothing heading-shaped follows it.
  [verdict-redraft-with-payload-under-half.json]=pass
  # gha#857 review round 2, finding 10: the shape the pair defect actually
  # needed. Every other correction fixture CONFIRMS the review it follows, so
  # the payload and the prose agree and no cross-script assertion can see the
  # tie-break at all. Here the correction RETRACTS, which is the case where a
  # stale payload deciding turns require-clean-verdict green over an explicit
  # withdrawal.
  [verdict-then-retracting-correction.json]=pass
  # gha#857 review round 4, finding 9: the third cell of the payload matrix.
  # The fixtures covered (draft with, block without), (both with) and (neither),
  # and both this script's comment and the changelog assert that LENGTH decides
  # a payload-free draft followed by a payload-BEARING block -- an assertion
  # with no fixture behind it, so simplifying the rule to "a payload-bearing
  # block always supersedes" would have turned nothing red.
  [verdict-payload-free-draft-then-payload.json]=pass
  # gha#857 review round 7: the threshold is "at least half", and its `>=`
  # is observable only at EXACTLY half. No other fixture lands there -- the
  # nearest are 0.48 and 0.53 -- so flipping the operator to `>` left all 59
  # passing. This block is 330 characters against a 660-character draft, to
  # the character, so it supersedes and only the redraft is posted.
  [verdict-redraft-exactly-half.json]=pass
  # gha#850: the other side of the threshold. A genuine redraft that trimmed
  # its predecessor, still at least half its length, supersedes it -- only the
  # second draft is posted.
  [verdict-redraft-trimmed.json]=pass
  # gha#850 round 2: the payload asymmetry. A review carrying the review-data
  # payload followed by a correction at 0.66 of its length with no payload is
  # still a correction, so both are posted; length alone would have dropped
  # the review. Its marker is spelled `<!-- REVIEW-DATA:` and the quoting
  # fixture's `<!--review-data:`, so the detector's case-folding and
  # whitespace tolerance are each pinned by one fixture.
  [verdict-then-long-correction-no-payload.json]=pass
  # gha#850 round 2: the length boundary, pinned from both sides with no
  # payload on either block. 0.48 is kept as a correction; 0.53 supersedes.
  [verdict-then-correction-near-half.json]=pass
  [verdict-redraft-just-over-half.json]=pass
  # gha#850 round 3: the payload test reads stripped text. A correction that
  # QUOTES the marker inside a fence carries no payload, so it is kept; a
  # raw-text test would read it as payload-bearing and drop the review.
  [verdict-then-correction-quoting-payload-marker.json]=pass
  # gha#850 round 4: three payload-less heading blocks of 0.68 and 0.59 of
  # the one before. The second is a redraft (above half the review); the
  # third is a correction, because it is under half the LONGEST held draft.
  # Posted: second and third.
  [verdict-shrinking-chain-no-payload.json]=pass
  # gha#850 round 4: the same chain behind a stray one-line heading. The
  # floor is the longest draft held so far, so the stray block does not
  # make it vacuous; anchoring the floor on the FIRST heading block did.
  [verdict-stray-heading-then-shrinking-chain.json]=pass
  # gha#850 round 4: the marker quoted in an INLINE code span, which the
  # stripper does not remove. The payload test is anchored at line start,
  # so the span is not a payload and the review is kept.
  [verdict-then-correction-inline-span-marker.json]=pass
  [verdict-not-last-block.json]=pass
  [verdict-via-inline-comment-tool.json]=pass
  [verdict-via-gh-comment-heredoc.json]=pass
  [verdict-via-gh-comment-heredoc-tag-in-body.json]=pass
  [verdict-via-gh-comment-heredoc-dash-tab.json]=pass
  [verdict-via-gh-comment-heredoc-crlf.json]=pass
  [denied-bash-comment-not-trusted.json]=fail-stub
  [claim-comment-deferred-review.json]=fail
  [claim-comment-deferred-verdict-only.json]=fail
  [short-circuit-no-result.json]=fail-short-circuit
  # gha#531: a real execution file can carry `permission_denials` (an array
  # of denial-detail objects) with NO `permission_denials_count` scalar at
  # all -- the count must fall back to the array's length rather than
  # defaulting to the MISSING sentinel, which would wrongly force `fail`
  # (no retry) even when the true count is within the stub-retry threshold.
  [permission-denials-array-only-low-count.json]=fail-stub
  [permission-denials-array-only-high-count.json]=fail
  # gha#540 & gha#756: a mixed-tool denial array where unparameterized Task
  # denials (6) are subtracted as intended denials, leaving 5 starvation
  # denials (<= max_denials 5). Pins that unparameterized Task denials are
  # excluded from the retry gate, yielding a retryable stub rather than high-denial.
  [permission-denials-mixed-tools.json]=fail-stub
  # gha#540: a denial array carrying entries the summarizer cannot index -- a
  # string `tool_input`, and a bare string where an object belongs. The
  # OUTCOME is the point here: without `?`-suppressed lookups the jq filter
  # raises "Cannot index string with string", `set -e` aborts the script at
  # exit 5, and the review is never classified at all -- so this fixture
  # asserts the ordinary `fail-stub` verdict is still reached (3 denials, at
  # or under the threshold), not merely that some log line appeared.
  [permission-denials-malformed-entries.json]=fail-stub
)

# For `pass` fixtures where the posted review_text_file's content matters
# (gha#173): the block it must contain, and a block it must NOT contain.
declare -A must_contain=(
  # gha#2494: a structured CLEAN that agrees with clean prose is appended.
  [structured-output-clean-agrees-with-prose.json]='"source":"json-schema"'
  # gha#2494: the schema-checked structured_output is appended as the last
  # review-data payload, so it outranks the prose payload's CLEAN.
  [structured-output-overrides-prose-payload.json]='"source":"json-schema"'
  [structured-output-open-fence-after-payload.json]='"source":"json-schema"'
  # gha#2871: the appended payload carries the text's own NON_CODE claim, in
  # jq's compact form (the prose payload has spaces), not the structured CODE.
  [structured-output-keeps-prose-non-code.json]='"source":"json-schema","new_commits":"NON_CODE","new_commits_read":["abcdef1"]'
  # gha#2871: with one unreviewed commit, "no code changed" in the verdict and a
  # NON_CODE list that matches the computed range, the guard still appends; it
  # fails if UNREVIEWED_SHAS stops reaching the guard's classifier call.
  [structured-output-non-code-range-relayed.json]='"source":"json-schema"'
  # gha#857 review, finding 4: this was the LAST pass fixture with no content
  # assertion at all (verdict-label-format.json, the other one on origin/main,
  # gained its needle earlier in this branch), which made it the only one the
  # -s check above was uniquely load-bearing for. Pinning its text gives the
  # ordinary content path something to catch here too, so -s is a backstop
  # rather than the sole guard for one fixture.
  [genuine-finished-review.json]='the diff is small and self-contained'
  [verdict-not-last-block.json]='Ready for merge'
  # The needle is the MIDDLE, non-verdict block: it discriminates both the
  # pre-#710 tail-only extraction (which drops it along with block A) and a
  # hypothetical first+last-only join (which keeps A but drops it).
  [verdict-split-across-blocks.json]='middle-pass rerun of the suite'
  # Two needles in one: the third draft, and the tail AFTER it (a line-start
  # Verdict: line, no heading), which must be kept -- narrowing the span end
  # to the last heading block drops the tail.
  [verdict-redrafted-thrice.json]='gamma-pass fixture table'
  [verdict-then-quoted-heading.json]='epsilon-pass analysis'
  [verdict-then-mismatched-fence.json]='zeta-pass analysis'
  [verdict-then-trailing-text-closer.json]='eta-pass analysis'
  [verdict-then-indented-heading.json]='theta-pass analysis'
  [verdict-redraft-after-tab-fence.json]='iota-pass second draft'
  [verdict-then-tab-inside-fence.json]='kappa-pass analysis'
  # gha#850: the review's analysis. The last-heading rule drops it; so does a
  # comparison against the PREVIOUS heading block rather than the held draft,
  # since the second correction is comparable in size to the first.
  [verdict-then-appended-correction.json]='lambda-pass analysis'
  # The label block, which is exactly what the guard preserves.
  [verdict-label-block-before-kept-draft.json]='upsilon-pass label block'
  [verdict-redraft-with-payload-under-half.json]='phi-pass first draft'
  [verdict-then-retracting-correction.json]='chi-pass analysis'
  [verdict-payload-free-draft-then-payload.json]='psi-pass draft'
  [verdict-redraft-exactly-half.json]='omega-pass redraft'
  [verdict-redraft-trimmed.json]='mu-pass trimmed redraft'
  [verdict-then-long-correction-no-payload.json]='nu-pass analysis'
  # gha#857 review round 5: the label-form verdict has no authored heading,
  # so $hidx is empty; an unguarded floor init indexed $blocks with null
  # and posted nothing while the suite stayed green. Pinned by content.
  [verdict-label-format.json]='**Verdict:** Ready for merge.'
  [verdict-then-correction-near-half.json]='xi-pass analysis'
  [verdict-redraft-just-over-half.json]='omicron-pass second draft'
  [verdict-then-correction-quoting-payload-marker.json]='pi-pass analysis'
  [verdict-shrinking-chain-no-payload.json]='rho-pass second draft'
  [verdict-stray-heading-then-shrinking-chain.json]='sigma-pass second draft'
  [verdict-then-correction-inline-span-marker.json]='tau-pass analysis'
  # gha#391: confirms review_text_file carries the actual posted verdict, not
  # just an empty/fallback string from the is_error early-fail path.
  [is-error-success-with-verdict.json]='Ready for merge'
  # gha#218 review finding 2: review_text_file must carry the actual
  # verdict-bearing content (from the inline-comment tool's body), not
  # just fall back to the narration text block that happens to satisfy
  # the pass/fail scan.
  [verdict-via-inline-comment-tool.json]='Ready for merge'
  # The review lives inside a `gh pr comment ... <<EOF ... EOF` heredoc body.
  # review_text_file must carry that unwrapped body, not the raw command
  # string (which would post a literal `gh pr comment ...` block to the PR).
  [verdict-via-gh-comment-heredoc.json]='One real finding on line 12'
  # gha#318 review finding 1: the review body itself contains lines that start
  # with the heredoc tag (`EOF markers must...`, and an indented `    EOF`
  # inside a quoted shell example) before the real terminator. Only a
  # whole-line terminator match reaches the verdict below them; a
  # word-boundary or leading-whitespace-tolerant one stops at the first of
  # those and posts a review truncated to its first heading.
  [verdict-via-gh-comment-heredoc-tag-in-body.json]='Ready for merge'
  # The <<- form strips leading TABS from the body, so the posted text must
  # come out de-indented -- tab-indented markdown renders as a code block.
  [verdict-via-gh-comment-heredoc-dash-tab.json]='### Verdict'
  # A CRLF transcript: the terminator is still found, and the posted body
  # comes out with the carriage returns stripped rather than carrying them
  # into the PR comment (gha#318 review round 2).
  [verdict-via-gh-comment-heredoc-crlf.json]='**Ready for merge**'
  # gha#520: the verdict survives the 429 -- review_text_file must carry the
  # posted verdict rather than an empty fallback from the error path.
  [quota-exhausted-midrun-with-verdict.json]='Ready for merge'
)
# gha#808 review: a second must-contain needle where one fixture pins two
# claims. Checked exactly like must_contain.
declare -A must_also_contain=(
  # HTML5 also closes a comment on "--!>", so every ">" is escaped.
  [structured-output-clean-agrees-with-prose.json]='see --!\u003e here'
  # A "-->" inside a string must not close the hidden comment early.
  [structured-output-overrides-prose-payload.json]='quote --\u003e breaks the comment'
  [verdict-redrafted-thrice.json]='delta-pass tail is retained'
  # gha#850: the last correction, so the span still runs to the end.
  [verdict-then-appended-correction.json]='lambda-pass correction'
  [verdict-label-block-before-kept-draft.json]='upsilon-pass correction'
  [verdict-redraft-with-payload-under-half.json]='phi-pass redraft'
  [verdict-then-retracting-correction.json]='chi-pass retraction'
  [verdict-payload-free-draft-then-payload.json]='psi-pass follow-up'
  [verdict-then-long-correction-no-payload.json]='nu-pass correction'
  [verdict-then-correction-near-half.json]='xi-pass correction'
  [verdict-then-correction-quoting-payload-marker.json]='pi-pass correction'
  [verdict-shrinking-chain-no-payload.json]='rho-pass correction'
  [verdict-stray-heading-then-shrinking-chain.json]='sigma-pass correction'
  [verdict-then-correction-inline-span-marker.json]='tau-pass correction'
)

# gha#850: the fixtures whose posted text carries more than one authored
# verdict heading on purpose -- the review's, then one per appended
# correction. Keyed by a per-fixture ceiling, so one concatenated extra
# draft still fails the gha#805 invariant for each of them.
declare -A max_verdict_headings=(
  # gha#2871: a NON_CODE payload, then a later verdict heading that supersedes it.
  [structured-output-superseded-non-code-not-relayed.json]=2
  # gha#2494: the review and its retracting correction both carry a heading.
  [structured-output-clean-cannot-override-retraction.json]=2
  [verdict-then-appended-correction.json]=3
  [verdict-then-long-correction-no-payload.json]=2
  [verdict-then-correction-near-half.json]=2
  [verdict-then-correction-quoting-payload-marker.json]=2
  [verdict-shrinking-chain-no-payload.json]=2
  [verdict-stray-heading-then-shrinking-chain.json]=2
  [verdict-then-correction-inline-span-marker.json]=2
  [verdict-label-block-before-kept-draft.json]=2
  [verdict-redraft-with-payload-under-half.json]=2
  [verdict-then-retracting-correction.json]=2
  [verdict-payload-free-draft-then-payload.json]=2
)

# gha#857 review round 2, finding 10: what this suite asserts is what gets
# POSTED, and it never classifies it -- which is exactly why the gha#850 span
# change and the gha#857 classifier tie-break could be individually correct and
# broken as a pair. Neither file's own suite had the other's shape. So EVERY
# fixture whose posted text carries more than one authored verdict
# heading asserts the answer the consumer gives on it, in the
# `clean=<x> verdict=<y>` form classify-review-verdict.sh writes, plus two
# single-statement controls (genuine-finished-review.json and
# verdict-redraft-trimmed.json, whose redraft supersedes so only one statement
# is posted) so a table covering only the interesting shapes cannot drift into
# asserting nothing about the ordinary one.
# Each expectation is read off the fixture's own stated verdict lines, never
# off what the scripts currently emit -- recording the latter pins whatever
# behaviour exists as the contract (gha#857 review round 2, finding 10, and
# round 3, finding 4).
declare -A expected_verdict=(
  # gha#2494: a structured CLEAN may not loosen a prose rejection or a
  # gha#857 retraction; it is not appended and the text decides.
  [structured-output-clean-cannot-override-rejection.json]='clean=false verdict=needs-more-work'
  [structured-output-clean-cannot-override-retraction.json]='clean=false verdict=needs-more-work'
  [structured-output-clean-agrees-with-prose.json]='clean=true verdict=ready-for-merge'
  # gha#2494: the prose and its own payload say CLEAN; the appended
  # structured_output says NOT_CLEAN, and the last payload decides.
  [structured-output-overrides-prose-payload.json]='clean=false verdict=needs-more-work'
  # gha#2998: the replaced block is the one the classifier finds here.
  [structured-output-open-fence-after-payload.json]='clean=false verdict=needs-more-work'
  # A structured_output that is not an object is not appended, so the
  # prose payload decides as before.
  [structured-output-malformed-ignored.json]='clean=true verdict=ready-for-merge'
  [structured-output-cannot-add-non-code.json]='clean=true verdict=ready-for-merge'
  # Classified here with no unreviewed count, the posted text (no appended
  # payload) states Ready for merge; the run's real count is what refused it.
  [structured-output-superseded-non-code-not-relayed.json]='clean=true verdict=ready-for-merge'
  [structured-output-non-code-range-relayed.json]='clean=true verdict=ready-for-merge'
  [structured-output-keeps-prose-non-code.json]='clean=true verdict=ready-for-merge'
  # gha#862: its correction quotes the payload marker in an inline code span.
  # Pre-#862, strip_machine_payloads saw the unterminated `<!--` inside that
  # span and blanked the body. With spans stripped first, it correctly classifies clean.
  [verdict-then-correction-inline-span-marker.json]='clean=true verdict=ready-for-merge'
  # Every block of this one states Ready for merge -- its corrections confirm
  # rather than retract -- so clean is the right answer here. Read each
  # expectation off the fixture's own verdict lines; the first draft of this
  # table guessed needs-more-work for it and the suite caught the guess.
  [verdict-then-appended-correction.json]='clean=true verdict=ready-for-merge'
  [verdict-label-block-before-kept-draft.json]='clean=true verdict=ready-for-merge'
  [verdict-redraft-with-payload-under-half.json]='clean=false verdict=needs-more-work'
  [verdict-then-long-correction-no-payload.json]='clean=true verdict=ready-for-merge'
  [verdict-redraft-trimmed.json]='clean=true verdict=ready-for-merge'
  [genuine-finished-review.json]='clean=true verdict=ready-for-merge'
  # The one entry that fails if the classifier stops standing its payload
  # fast path down: the review says CLEAN in its payload, the correction says
  # Needs more work in prose, and only the supersession rule prefers the
  # latter.
  [verdict-then-retracting-correction.json]='clean=false verdict=needs-more-work'
  # Its own payload and prose agree on NOT_CLEAN, and nothing heading-shaped
  # follows that payload, so the fast path decides and agrees with both.
  [verdict-payload-free-draft-then-payload.json]='clean=false verdict=needs-more-work'
  # By hand, not by the derived check: one authored heading beside a label-form
  # statement is two statements and declares no ceiling, so this is the shape
  # the derived check structurally cannot reach.
  [verdict-split-across-blocks.json]='clean=true verdict=ready-for-merge'
  # The remaining multi-statement fixtures. Each states Ready for merge in
  # every block, so clean is what their own content warrants.
  [verdict-then-correction-near-half.json]='clean=true verdict=ready-for-merge'
  [verdict-then-correction-quoting-payload-marker.json]='clean=true verdict=ready-for-merge'
  [verdict-shrinking-chain-no-payload.json]='clean=true verdict=ready-for-merge'
  [verdict-stray-heading-then-shrinking-chain.json]='clean=true verdict=ready-for-merge'
)

declare -A must_not_contain=(
  [structured-output-clean-cannot-override-rejection.json]='json-schema'
  [structured-output-clean-cannot-override-retraction.json]='json-schema'
  [structured-output-malformed-ignored.json]='json-schema'
  # gha#2998: no earlier CLEAN block survives beside a checked NOT_CLEAN.
  [structured-output-overrides-prose-payload.json]='"verdict": "CLEAN"'
  [structured-output-open-fence-after-payload.json]='"verdict": "CLEAN"'
  # gha#2871: the structured output may not add a NON_CODE claim the text
  # does not make (tighten-only, gha#2494).
  [structured-output-cannot-add-non-code.json]='NON_CODE'
  # gha#2871: a later verdict heading supersedes the NON_CODE payload, so with
  # the real unreviewed count the text alone is not clean and the structured
  # CLEAN is not appended. Classified with no count, the text would pass.
  [structured-output-superseded-non-code-not-relayed.json]='json-schema'
  [structured-output-non-code-range-mismatch-not-relayed.json]='json-schema'
  # gha#857 review round 7: at EXACTLY half the later block supersedes, so the
  # first draft must not be posted. With `>` instead of `>=` it is kept and
  # this needle appears.
  [verdict-redraft-exactly-half.json]='omega-pass first draft'
  # gha#805: the superseded first draft must not be posted. Its needle is
  # what the pre-#805 span rule (first verdict block through last) keeps.
  [verdict-redrafted-thrice.json]='alpha-pass fixture table'
  [verdict-redraft-after-tab-fence.json]='iota-pass first draft'
  # gha#850: a trimmed redraft above the threshold still supersedes. Raising
  # the threshold to "at least as long" keeps the first draft and fails here.
  [verdict-redraft-trimmed.json]='mu-pass first draft'
  # gha#850 round 2: 0.53 with no payload on either block still supersedes.
  [verdict-redraft-just-over-half.json]='omicron-pass first draft'
  # gha#850 round 4: the first draft is superseded by the second; without
  # the absolute floor the third would supersede the second as well.
  [verdict-shrinking-chain-no-payload.json]='rho-pass first draft'
  [verdict-stray-heading-then-shrinking-chain.json]='sigma-pass first draft'
  [verdict-not-last-block.json]="I've posted my findings"
  [verdict-via-inline-comment-tool.json]="Posted the inline finding and a summary comment ending in"
  [verdict-via-gh-comment-heredoc.json]='gh pr comment'
  [verdict-via-gh-comment-heredoc-tag-in-body.json]='gh pr comment'
  [verdict-via-gh-comment-heredoc-dash-tab.json]=$'\t### Verdict'
  [verdict-via-gh-comment-heredoc-crlf.json]=$'\r'
)

# gha#540: what the script LOGS, as distinct from what it posts or how it
# exits. The count on its own sent two readers to a wrong cause for the same
# failure, so the denied tool NAMES are behaviour worth pinning rather than
# incidental output -- and every direction below fails silently if it
# regresses (a missing name reads as a quiet log, not as a broken check).
#
# Each entry is a substring the script's combined stdout/stderr must contain.
declare -A must_log=(
  # Grouping, count-descending ordering, and one argument sample PER TOOL --
  # the six Task denials must appear in their own sample rather than being
  # crowded out by alphabetically-earlier arguments from other tools.
  [permission-denials-mixed-tools.json]='Denied tools: Taskx6 Bashx3 WebFetchx2 (sample: Task: review one file; Bash: gh api repos/Morrison-Lab/gha/pulls/1; WebFetch: https://example.invalid/spec)'
  # The array-length fallback path (no scalar count) still names the tools.
  [permission-denials-array-only-high-count.json]='Denied tools: Bashx8 (sample: Bash: gh api repos/x/y)'
  # NOT gated on the over-threshold branch: a low-count run is retried and can
  # stub again, so it needs the same diagnostic.
  [permission-denials-array-only-low-count.json]='Denied tools: Bashx5 (sample: Bash: gh pr diff 1744)'
  # The mirror of the gha#531 case: a scalar count with NO array. Saying so
  # explicitly matters -- an empty list would read as "nothing was denied",
  # which is the fail-open direction.
  # Anchored on the whole log line, not the bare phrase "names unavailable":
  # the over-threshold annotation carries that phrase too, as its own
  # ${denied_summary:-...} fallback, so a shorter needle passes even when this
  # log line is deleted -- confirmed by mutation, which is how the first draft
  # of this assertion was caught passing vacuously.
  # A malformed entry degrades to `unknown` / the tool name rather than
  # taking the summary (or the script) down with it.
  [permission-denials-malformed-entries.json]='Denied tools: Bashx1 WebFetchx1 unknownx1'
  [stub-gha198-high-denial-count.json]='Denied tools: names unavailable -- the execution result carries no permission_denials array'
  # An UNPARSEABLE count is a different fact from a known-positive count with
  # no array, and must not borrow its wording: the first says nothing about
  # whether any denial occurred (gha#544 review).
  [denied-comment-null-denials-not-trusted.json]='Denied tools: unknown -- the denial count itself could not be parsed'
  # gha#551: the executed-spawn arithmetic is logged where it is computed, so
  # a triager can see the subtraction (uses minus denied) rather than only
  # the verdict. Anchored on the whole line: the counts are what a broken
  # subtraction would silently change.
  [stub-background-agents-executed.json]='executed_background_spawns=2 (tool_use with run_in_background != false: 2; denied: 0)'
  # gha#1005: the annotation names the remedy and quotes the API message.
  [is-error-success-auth-401.json]='rejected the configured credential (HTTP 401; gha#1005). Regenerate it with `claude setup-token`'
)
declare -A must_not_log=(
  # The redaction case is NOT here -- it is generated at runtime below, since a
  # committed credential-shaped literal would trip the `secrets` job's own
  # history scan forever after.
  # A clean run must not gain a "Denied tools:" line at all -- the summary is
  # a diagnostic for denials, not noise on every review.
  #
  # TWO fixtures, and the second is the one that matters: `denials` is
  # three-valued (a real 0, a real positive count, or the 999999 UNKNOWN
  # sentinel), so a guard written as `denials != 0` treats unknown as
  # positive. genuine-finished-review.json cannot catch that -- its count is
  # a literal 0, so the branch never fires for it either way, and the first
  # draft of this map passed while a CLEAN PASS was being told it had
  # denials. is-error-success-with-verdict.json carries
  # `permission_denials_count: null`, which is the case that discriminates.
  [genuine-finished-review.json]='Denied tools'
  [is-error-success-with-verdict.json]='Denied tools'
  # Same sentinel, reaching the over-threshold annotation instead of the log
  # line: it must say "unknown", never the no-array wording.
  [denied-comment-null-denials-not-trusted.json]='names unavailable'
)

assert_log() {
  local fixture="$1" log_file="$2"
  if [[ -n "${must_log[$fixture]:-}" ]] && ! grep -qF "${must_log[$fixture]}" "$log_file"; then
    echo "::error::fixture $fixture: log is missing expected text: ${must_log[$fixture]}"
    return 1
  fi
  if [[ -n "${must_not_log[$fixture]:-}" ]] && grep -qF "${must_not_log[$fixture]}" "$log_file"; then
    echo "::error::fixture $fixture: log contains text it must not: ${must_not_log[$fixture]}"
    return 1
  fi
  return 0
}

# total_cost_usd is written unconditionally whenever a result object is
# parsed (gha#219) — every fixture below has one, so every fixture asserts
# an exact cost regardless of its pass/fail/fail-stub/skip outcome. Values
# are each fixture's result.total_cost_usd, verbatim as `jq -r` prints it.
declare -A expected_cost=(
  [structured-output-clean-cannot-override-rejection.json]=0.5
  [structured-output-clean-cannot-override-retraction.json]=0.5
  [structured-output-clean-agrees-with-prose.json]=0.5
  [structured-output-overrides-prose-payload.json]=0.5
  [structured-output-open-fence-after-payload.json]=0.5
  [structured-output-malformed-ignored.json]=0.5
  [structured-output-cannot-add-non-code.json]=0.5
  [structured-output-superseded-non-code-not-relayed.json]=0.5
  [structured-output-non-code-range-relayed.json]=0.5
  [structured-output-non-code-range-mismatch-not-relayed.json]=0.5
  [structured-output-keeps-prose-non-code.json]=0.5
  [genuine-finished-review.json]=0.42
  [spawn-denials-only-retryable.json]=4.21
  [verdict-split-across-blocks.json]=1.11
  [verdict-redrafted-thrice.json]=2.34
  [verdict-then-quoted-heading.json]=1.42
  [verdict-then-mismatched-fence.json]=1.43
  [verdict-then-trailing-text-closer.json]=1.44
  [verdict-then-indented-heading.json]=1.45
  [verdict-redraft-after-tab-fence.json]=1.46
  [verdict-then-tab-inside-fence.json]=1.47
  [verdict-then-appended-correction.json]=1.48
  [verdict-redraft-trimmed.json]=1.49
  [verdict-then-long-correction-no-payload.json]=1.5
  [verdict-then-correction-near-half.json]=1.51
  [verdict-redraft-just-over-half.json]=1.52
  [verdict-then-correction-quoting-payload-marker.json]=1.53
  [verdict-shrinking-chain-no-payload.json]=1.54
  [verdict-stray-heading-then-shrinking-chain.json]=1.55
  [verdict-then-correction-inline-span-marker.json]=1.56
  [verdict-label-block-before-kept-draft.json]=1.57
  [verdict-redraft-with-payload-under-half.json]=1.58
  [verdict-then-retracting-correction.json]=1.59
  [verdict-payload-free-draft-then-payload.json]=1.6
  [verdict-redraft-exactly-half.json]=1.61
  [spawn-denials-plus-starved-calls.json]=3.9
  [stub-background-agents-executed.json]=4.19
  [stub-background-agents-omitted-param.json]=4.18
  [stub-sync-agents-only.json]=4.17
  [stub-denied-bg-spawns-in-transcript.json]=4.16
  [stub-pr171-waiting-background-agents.json]=0.05
  [structured-output-open-fence-no-payload.json]=0.5
  [structured-output-stray-fence-rerun.json]=0.5
  [structured-output-no-new-commits-claim.json]=0.5
  [stub-pr171-remaining-review-agents.json]=0.08
  [stub-sparta590-scheduled-wakeup.json]=0.03
  [stub-sparta590-unnecessary-call.json]=0.03
  [stub-gha198-high-denial-count.json]=2.2062398500000007
  [empty-review-text.json]=0.01
  [is-error-result.json]=0.15
  [is-error-success-with-verdict.json]=6.23
  [is-error-success-no-verdict.json]=0.97
  [is-error-success-turn1-zerocost.json]=0
  [is-error-success-auth-401.json]=0
  [is-error-success-denied-comment-null-denials.json]=1.1
  [denied-comment-null-denials-not-trusted.json]=1.1
  [quota-exhausted.json]=0
  [quota-exhausted-with-message.json]=0
  [quota-exhausted-midrun.json]=4.100043149999999
  [quota-exhausted-midrun-with-verdict.json]=4.31
  [verdict-label-format.json]=0.31
  [verdict-not-last-block.json]=0.37
  [verdict-via-inline-comment-tool.json]=0.55
  [verdict-via-gh-comment-heredoc.json]=0.61
  [verdict-via-gh-comment-heredoc-tag-in-body.json]=0.72
  [verdict-via-gh-comment-heredoc-dash-tab.json]=0.83
  [verdict-via-gh-comment-heredoc-crlf.json]=0.94
  [denied-bash-comment-not-trusted.json]=0.4
  [claim-comment-deferred-review.json]=0.67
  [claim-comment-deferred-verdict-only.json]=0.42
  [short-circuit-no-result.json]=""
  [permission-denials-array-only-low-count.json]=4.21
  [permission-denials-array-only-high-count.json]=3.5
  [permission-denials-mixed-tools.json]=2.75
  [permission-denials-malformed-entries.json]=1.25
  [span-jq-runtime-error.json]=0.2
)

# gha#543: which failure each non-zero exit reports. claude-code-review.yml's
# review-failure comment is written from this, so a wrong kind produces a
# confidently wrong explanation on the PR -- a worse outcome than the silence
# it replaced, and one nothing else in this suite can see (the exit code and
# stub_review are identical across `hard-error`, `no-output`, and
# `high-denial`).
#
# Asserted for EVERY fixture, not only the failing ones: a `pass` or `skip`
# fixture must write no failure_kind at all, since a stale kind left on a
# clean run is what would let the comment describe a failure that did not
# happen.
declare -A expected_kind=(
  [stub-pr171-waiting-background-agents.json]=stub
  [structured-output-open-fence-no-payload.json]=contradictory-verdict
  # Only a classification with the head SHA reads past the stray fence of a
  # quoted diff (gha#1021) and finds the prose verdict clean.
  [structured-output-stray-fence-rerun.json]=contradictory-verdict
  # The text claims no new commits, which only a nonzero count holds against
  # it, and the later readers use a count of 0.
  [structured-output-no-new-commits-claim.json]=contradictory-verdict
  [stub-pr171-remaining-review-agents.json]=stub
  [stub-sparta590-scheduled-wakeup.json]=stub
  [stub-sparta590-unnecessary-call.json]=stub
  [denied-bash-comment-not-trusted.json]=stub
  [permission-denials-array-only-low-count.json]=stub
  [permission-denials-malformed-entries.json]=stub
  [stub-gha198-high-denial-count.json]=high-denial
  [spawn-denials-only-retryable.json]=stub
  [spawn-denials-plus-starved-calls.json]=high-denial
  [stub-background-agents-executed.json]=background-agent
  [stub-background-agents-omitted-param.json]=background-agent
  # All spawns synchronous: the new kind must NOT claim it (gha#551).
  [stub-sync-agents-only.json]=stub
  # All spawns denied: none executed, so the retry survives (gha#551).
  [stub-denied-bg-spawns-in-transcript.json]=stub
  [permission-denials-array-only-high-count.json]=high-denial
  [permission-denials-mixed-tools.json]=stub
  # A denied `gh pr comment` leaves the count non-zero but unparseable/known
  # -- these reach the no-verdict branch, and which side of the threshold
  # they land on is what decides the kind. Both carry the 999999 sentinel,
  # which is above it.
  [is-error-success-denied-comment-null-denials.json]=hard-error
  [denied-comment-null-denials-not-trusted.json]=high-denial
  [is-error-result.json]=hard-error
  [is-error-success-no-verdict.json]=hard-error
  [is-error-success-turn1-zerocost.json]=hard-error
  [is-error-success-auth-401.json]=auth-rejected
  [span-jq-runtime-error.json]=hard-error
  [empty-review-text.json]=no-output
  [short-circuit-no-result.json]=short-circuit
  [claim-comment-deferred-review.json]=deferred
  [claim-comment-deferred-verdict-only.json]=deferred
)

# gha#543: `max_denials` is emitted so the review-failure comment can quote
# the threshold this run actually compared against, instead of restating the
# script's default in a second file (the two-declarations-of-one-default
# problem gha#303 pinned a test against).
#
# Asserted as an INVARIANT rather than per fixture: it is written immediately
# after `denials`, unconditionally, so the two must always co-occur. Keying on
# that relationship rather than on a per-fixture table means a fixture added
# later cannot forget to declare it -- and it pins the value, so a caller
# reading an empty output and silently falling back to a hard-coded 5 would
# still be caught here rather than on a live review.
assert_max_denials() {
  local output_file="$1"
  local denials max_denials
  denials="$(sed -n 's/^denials=//p' "$output_file" | tail -1)"
  max_denials="$(sed -n 's/^max_denials=//p' "$output_file" | tail -1)"
  if [[ -z "$denials" ]]; then
    # Exited before the denial count was computed (no result object, or an
    # early quota skip). Neither output should be present.
    [[ -z "$max_denials" ]]
  else
    [[ "$max_denials" == "5" ]]
  fi
}

# gha#548 review, finding 8: `denied_tools` is written immediately after
# `denials`, so the two must co-occur -- present together, or absent together.
#
# This pins a CONTRACT that was previously only asserted in prose, and asserted
# wrongly: run-review-guard's own docs claimed the output was "set on every
# exit path", which is false for the two short-circuit exits that return before
# the denial count exists. Prose cannot be run; this can. The distinction
# matters to a caller, because an ABSENT value means "never counted" while an
# EMPTY-but-present one means "counted, and there were none" -- and only the
# second licenses saying the reviewer was not blocked by permissions.
#
# Note `grep -q '^denied_tools='` rather than a non-empty check: the value is
# legitimately empty on a zero-denial run, so presence and content are
# different questions and only presence is the invariant here.
assert_denied_tools_presence() {
  local output_file="$1"
  local denials
  denials="$(sed -n 's/^denials=//p' "$output_file" | tail -1)"
  if [[ -z "$denials" ]]; then
    ! grep -q '^denied_tools=' "$output_file"
  else
    grep -q '^denied_tools=' "$output_file"
  fi
}

assert_kind() {
  local fixture="$1" output_file="$2"
  local want="${expected_kind[$fixture]:-}" got
  # tail -1: the script appends, and a fixture that trips two branches would
  # otherwise compare against the first. Only the last write is the verdict.
  got="$(sed -n 's/^failure_kind=//p' "$output_file" | tail -1)"
  [[ "$got" == "$want" ]]
}

assert_cost() {
  local fixture="$1" output_file="$2"
  local want="${expected_cost[$fixture]:-}" got
  got="$(sed -n 's/^total_cost_usd=//p' "$output_file")"
  [[ "$got" == "$want" ]]
}

assert_pass() {
  local fixture="$1" exit_code="$2" output_file="$3"
  [[ "$exit_code" -eq 0 ]] && grep -q '^review_text_file=' "$output_file" || return 1

  local posted_file
  posted_file="$(sed -n 's/^review_text_file=//p' "$output_file")"
  # gha#857 review round 5: a jq error in the span filter is swallowed and
  # leaves the posted file EMPTY under exit 0, which the key check alone
  # cannot see (gha#861). Every pass fixture posts something.
  #
  # It reports itself rather than falling through to the caller's generic
  # message (gha#857 review, finding 4): the exit code WAS 0 and
  # review_text_file WAS written, so "expected pass but got exit=0" describes
  # a recurrence in terms that read as contradicting it.
  if [[ ! -s "$posted_file" ]]; then
    echo "::error::$fixture posted an EMPTY review under exit 0 (gha#861): $posted_file" >&2
    return 1
  fi
  if [[ -n "${must_contain[$fixture]:-}" ]] && ! grep -qF "${must_contain[$fixture]}" "$posted_file"; then
    return 1
  fi
  if [[ -n "${must_also_contain[$fixture]:-}" ]] && ! grep -qF "${must_also_contain[$fixture]}" "$posted_file"; then
    return 1
  fi
  if [[ -n "${must_not_contain[$fixture]:-}" ]] && grep -qF "${must_not_contain[$fixture]}" "$posted_file"; then
    return 1
  fi
  if [[ -n "${expected_verdict[$fixture]:-}" ]]; then
    local verdict_out want_verdict got_verdict
    verdict_out="$(mktemp)"
    GITHUB_OUTPUT="$verdict_out" bash "$classify_script" "$posted_file" > /dev/null 2>&1 || true
    want_verdict="${expected_verdict[$fixture]}"
    got_verdict="clean=$(sed -n 's/^clean=//p' "$verdict_out" | tail -1) verdict=$(sed -n 's/^verdict=//p' "$verdict_out" | tail -1)"
    rm -f "$verdict_out"
    if [[ "$got_verdict" != "$want_verdict" ]]; then
      echo "::error::$fixture posted text classified '$got_verdict', expected '$want_verdict'" >&2
      return 1
    fi
  fi
  # gha#805, as an invariant over every posted review rather than one
  # fixture: a comment carries at most ONE authored verdict heading. A second
  # means two complete drafts were concatenated, whichever fixture produced
  # them. The gha#710 tail writes `Verdict:` without a heading, so it does
  # not count; nor does a heading inside a fenced block or a blockquote,
  # excluded here the same way the extractor excludes them (gha#808 review:
  # the first draft of this counted them, so a correct single-draft review
  # that quoted one example heading would have failed). No interval
  # expression in the awk, per this repo's mawk rule. This is a shape check
  # on our own extraction, not a verdict parse.
  # gha#850: an appended correction may legitimately carry its own heading,
  # so a fixture built to pin that shape declares how many headings its
  # posted text carries; every other fixture keeps the limit of one.
  local headings max_headings="${max_verdict_headings[$fixture]:-1}"
  headings="$(awk '
    # A fence closes only on the same character, at least as long as the
    # opener (CommonMark), mirroring the jq. No interval expressions.
    # Spaces only: a tab is four columns, so a tab-led fence line is
    # indented code (Copilot on gha#808). No interval expressions.
    match($0, /^ ? ? ?(```+|~~~+)/) {
      run = substr($0, RSTART, RLENGTH); sub(/^ +/, "", run)
      ch = substr(run, 1, 1); len = length(run)
      rest = substr($0, RSTART + RLENGTH)
      if (fence == "") { fence = ch; flen = len; next }
      if (ch == fence && len >= flen && rest ~ /^[ \t]*$/) { fence = ""; flen = 0; next }
    }
    fence != "" { next }
    /^[ \t]*>/ { next }
    # At most three leading spaces: a four-column or tab indent is indented
    # code or a lazy continuation, never a heading (gha#808 review round 3).
    # The trailing class is the word boundary the jq spells verdict\b, so
    # a "Verdicts" heading counts in neither; at least one space after the
    # hashes, and at most six of them, measured by run length rather than an
    # interval expression (Copilot on gha#808).
    tolower($0) ~ /^ ? ? ?#+[ \t]+verdict([^a-z0-9_]|$)/ {
      hashes = $0; sub(/^ */, "", hashes); sub(/[^#].*$/, "", hashes)
      if (length(hashes) <= 6) n++
    }
    END { print n + 0 }' "$posted_file")"
  if [[ "$headings" -gt "$max_headings" ]]; then
    echo "::error::$fixture: posted review carries $headings verdict headings, limit $max_headings (gha#805)"
    return 1
  fi
  return 0
}

assert_fail() {
  local exit_code="$1" output_file="$2"
  [[ "$exit_code" -ne 0 ]] && ! grep -q '^stub_review=true$' "$output_file"
}

assert_fail_stub() {
  local exit_code="$1" output_file="$2"
  [[ "$exit_code" -ne 0 ]] && grep -q '^stub_review=true$' "$output_file"
}

assert_fail_short_circuit() {
  local exit_code="$1" output_file="$2"
  [[ "$exit_code" -ne 0 ]] && grep -q '^action_short_circuit=true$' "$output_file"
}

# gha#804: a graceful skip names WHICH quota case fired, so the PR notice
# can say a configured credential was refused (or accepted, then 429'd)
# rather than guessing that no secret exists. Asserted per fixture, since
# the two skip shapes are exactly what the reason has to tell apart; the
# mid-run case must also carry the API's own message, single-line.
declare -A expected_quota_reason=(
  [quota-exhausted.json]=rejected-at-door
  [quota-exhausted-with-message.json]=rejected-at-door
  [quota-exhausted-midrun.json]=midrun-429
)
declare -A expected_quota_message=(
  [quota-exhausted.json]=""
  # Multi-line in the fixture; the guard collapses it, and this is the only
  # fixture whose door-path message is non-empty, so a broken door-path
  # extraction (wrong key, dropped gsub) has nowhere else to show.
  [quota-exhausted-with-message.json]="Invalid Authorization header value from CLAUDE_CODE_OAUTH_TOKEN: it contains a line break at character 56 (see the run log)"
  [quota-exhausted-midrun.json]="You've hit your weekly limit · resets Aug 20, 8pm (UTC)"
)

assert_skip() {
  local fixture="$1" exit_code="$2" output_file="$3"
  [[ "$exit_code" -eq 0 ]] && grep -q '^quota_exhausted=true$' "$output_file" || return 1
  local got_reason got_message
  got_reason="$(sed -n 's/^quota_reason=//p' "$output_file" | tail -1)"
  got_message="$(sed -n 's/^quota_message=//p' "$output_file" | tail -1)"
  [[ "$got_reason" == "${expected_quota_reason[$fixture]:-}" ]] || return 1
  [[ "$got_message" == "${expected_quota_message[$fixture]:-}" ]]
}

# The converse: a run that did not skip must not carry a reason. A stale
# reason on a passing run would make the posting job describe a skip that
# did not happen, and the with-verdict 429 fixture is the one that can leak
# one (hoisting the 429 block above the verdict check does it). Only this
# direction is asserted: the positive half is already pinned per fixture by
# assert_skip, so restating it here could never fail on its own.
assert_no_stale_quota_reason() {
  local output_file="$1"
  if grep -q '^quota_exhausted=true$' "$output_file"; then
    return 0
  fi
  ! grep -q '^quota_reason=' "$output_file"
}

# gha#2871: the unreviewed range a fixture's run sees, as claude-code-review.yml
# passes it to the guard step. Unset means none, as before.
declare -A fixture_unreviewed_commits=(
  [structured-output-no-new-commits-claim.json]=1
  [structured-output-superseded-non-code-not-relayed.json]=1
  [structured-output-non-code-range-relayed.json]=1
  [structured-output-non-code-range-mismatch-not-relayed.json]=1
)
declare -A fixture_unreviewed_shas=(
  [structured-output-superseded-non-code-not-relayed.json]=abcdef1000000000000000000000000000000000
  [structured-output-non-code-range-relayed.json]=abcdef1000000000000000000000000000000000
  # The text names abcdef1, but the computed range holds another commit.
  [structured-output-non-code-range-mismatch-not-relayed.json]=fedcba9000000000000000000000000000000000
)

failures=0
for fixture in "${!expected[@]}"; do
  want="${expected[$fixture]}"
  output_file="$(mktemp)"
  log_file="$(mktemp)"

  set +e
  UNREVIEWED_COMMITS="${fixture_unreviewed_commits[$fixture]:-0}" \
    UNREVIEWED_SHAS="${fixture_unreviewed_shas[$fixture]:-}" \
    GITHUB_OUTPUT="$output_file" bash "$check_script" "$fixtures_dir/$fixture" >"$log_file" 2>&1
  exit_code=$?
  set -e

  ok=false
  case "$want" in
    pass) assert_pass "$fixture" "$exit_code" "$output_file" && ok=true ;;
    fail) assert_fail "$exit_code" "$output_file" && ok=true ;;
    fail-stub) assert_fail_stub "$exit_code" "$output_file" && ok=true ;;
    fail-short-circuit) assert_fail_short_circuit "$exit_code" "$output_file" && ok=true ;;
    skip) assert_skip "$fixture" "$exit_code" "$output_file" && ok=true ;;
    *) echo "::error::unknown expected outcome '$want' for fixture $fixture"; exit 1 ;;
  esac

  if [[ "$ok" == "true" ]] && ! assert_no_stale_quota_reason "$output_file"; then
    echo "::error::$fixture: quota_reason leaked onto a run that did not skip (gha#804)"
    ok=false
  fi
  if [[ "$ok" == "true" ]] && ! assert_cost "$fixture" "$output_file"; then
    ok=false
    echo "::error::fixture $fixture: total_cost_usd mismatch (want ${expected_cost[$fixture]}, got $(sed -n 's/^total_cost_usd=//p' "$output_file"))"
  fi

  if [[ "$ok" == "true" ]] && ! assert_max_denials "$output_file"; then
    ok=false
    echo "::error::fixture $fixture: max_denials must accompany denials (denials=[$(sed -n 's/^denials=//p' "$output_file" | tail -1)], max_denials=[$(sed -n 's/^max_denials=//p' "$output_file" | tail -1)])"
  fi

  if [[ "$ok" == "true" ]] && ! assert_denied_tools_presence "$output_file"; then
    ok=false
    echo "::error::fixture $fixture: denied_tools must be present exactly when denials is (denials=[$(sed -n 's/^denials=//p' "$output_file" | tail -1)], denied_tools present=[$(grep -c '^denied_tools=' "$output_file")])"
  fi

  if [[ "$ok" == "true" ]] && ! assert_kind "$fixture" "$output_file"; then
    ok=false
    echo "::error::fixture $fixture: failure_kind mismatch (want [${expected_kind[$fixture]:-}], got [$(sed -n 's/^failure_kind=//p' "$output_file" | tail -1)])"
  fi

  if [[ "$ok" == "true" ]] && ! assert_log "$fixture" "$log_file"; then
    ok=false
  fi

  if [[ "$ok" == "true" ]]; then
    echo "OK   $fixture (expected $want, exit=$exit_code)"
  else
    echo "::error::fixture $fixture: expected $want but got exit=$exit_code"
    echo "--- script output ---"
    cat "$log_file"
    echo "--- GITHUB_OUTPUT ---"
    cat "$output_file"
    failures=$((failures + 1))
  fi
  rm -f "$output_file" "$log_file"
done

# Explicit non-existent file test (action short-circuit / missing execution file; gha#368)
output_file="$(mktemp)"
set +e
GITHUB_OUTPUT="$output_file" bash "$check_script" "$fixtures_dir/nonexistent-file.json" >/dev/null 2>&1
exit_code=$?
set -e
if [[ "$exit_code" -ne 0 ]] && grep -q '^action_short_circuit=true$' "$output_file" && grep -q '^no_execution_file=true$' "$output_file"; then
  echo "OK   nonexistent-file.json (expected fail-short-circuit, exit=$exit_code)"
else
  echo "::error::nonexistent-file.json did not report action_short_circuit=true and no_execution_file=true"
  failures=$((failures + 1))
fi
rm -f "$output_file"

# gha#540: the denied-command sample redacts token-shaped literals, because
# Actions masks a configured `secrets.*` value in a run log but not a
# credential the agent constructed itself.
#
# This fixture is BUILT HERE rather than committed, and the token is assembled
# from fragments rather than written out, because `check-secrets` scans this
# repo's own history -- a realistic dummy token in a committed file would trip
# that scan forever after, and no amount of later deletion undoes the commit
# that introduced it (see check-secrets/NOTES.md, "Its fixtures carry no credential-shaped
# strings, deliberately"). Generating it at test time is the same rule the
# `test-coverage` R-package fixture follows, applied to the one input that
# cannot be committed at all.
# Each credential shape gets its OWN run rather than sharing one fixture,
# because the sample quotes one entry per tool GROUP capped at three groups --
# so several denials sharing a tool name would leave all but the first unquoted,
# and the assertion would pass without the pattern ever being exercised. That is
# the vacuous-assertion shape this suite has already been caught by twice.
#
# Every secret is assembled from fragments at run time and none is committed:
# `check-secrets` scans this repo's own history, so a credential-shaped literal
# in a committed file trips that scan permanently, and deleting the file later
# does not reach the commit that introduced it.
#
# The four shapes below the first two were added in gha#548 review round 2,
# each measured leaking before the fix and redacted after. gha#543 is what made
# them matter: this string now reaches an unmasked PR comment, where Actions'
# secret masking -- the backstop that made GitHub-only coverage defensible when
# the destination was a run log -- does not apply at all.
_ghp="ghp_$(printf 'A%.0s' {1..36})"
_ant="sk-ant-$(printf 'B%.0s' {1..40})"
_finegrained="github_pat_$(printf 'C%.0s' {1..30})"
_opaque="Zm9vYmFyYmF6cXV4MTIzNDU2Nzg5MA=="
_hexpat="$(printf 'a1b2c3d4%.0s' {1..5})"
_urlpw="s3cr3tpassw0rdvalue"
# The "@" is assembled at run time for the same reason the credentials are,
# one layer over: `check-phi` runs across this repo's tree with the email
# detector on, and a committed `<word>@<host>.<tld>` literal is email-shaped
# whether or not it is a real address -- so the userinfo case below tripped
# that job even though every secret in it is generated. Splitting the "@" out
# keeps the committed file free of the shape, without blinding the phi scan to
# this whole directory via paths-ignore. Measured: reproduced locally with
# CI's own full detector set, fixed, re-run clean.
_at="@"

# label | secret that must not appear | the denied command carrying it
redaction_cases=(
  # These two carry their credential in a form NO other pattern can reach: not
  # an Authorization header (the generic backstop would catch it) and not URL
  # userinfo (the userinfo pattern would).
  # Written that way, the generic header backstop below catches them, so
  # deleting the vendor-prefix pattern they exist to test leaves the assertion
  # passing -- confirmed by mutation, which is how this exact confound was
  # caught here after being caught once already in a by-hand check. A test for
  # pattern X must be reachable ONLY by pattern X.
  "modern GitHub PAT|$_ghp|printf %s $_ghp > /tmp/token.txt"
  "Anthropic key|$_ant|ANTHROPIC_API_KEY=$_ant python3 probe.py"
  # Pre-existing pattern, previously untested -- the mutation sweep that
  # isolated the new shapes found it had no case at all, so deleting it turned
  # nothing red.
  "fine-grained GitHub PAT|$_finegrained|printf %s $_finegrained > /tmp/pat.txt"
  "lowercase scheme|$_opaque|curl -H 'authorization: bearer $_opaque' https://api.example.com"
  "uppercase header|$_opaque|curl -H 'AUTHORIZATION: Bearer $_opaque' https://api.example.com"
  "token scheme, legacy 40-hex PAT|$_hexpat|curl -H 'Authorization: token $_hexpat' https://api.github.com/x"
  "URL userinfo|$_urlpw|git clone https://alice:${_urlpw}${_at}github.com/o/r.git"
)

for case in "${redaction_cases[@]}"; do
  IFS='|' read -r label secret command <<< "$case"
  fixture="$(mktemp)"; output_file="$(mktemp)"; log_file="$(mktemp)"
  cat > "$fixture" <<REDACTION_FIXTURE
[
  {"type": "system", "subtype": "init"},
  {"type": "assistant", "message": {"content": [{"type": "text",
    "text": "A tool call was denied while fetching the diff."}]}},
  {"type": "result", "subtype": "success", "is_error": false,
   "num_turns": 9, "duration_ms": 60000, "total_cost_usd": 1.5,
   "permission_denials": [
     {"tool_name": "Bash", "tool_use_id": "toolu_1",
      "tool_input": {"command": "$command"}}
   ]}
]
REDACTION_FIXTURE
  set +e
  GITHUB_OUTPUT="$output_file" bash "$check_script" "$fixture" >"$log_file" 2>&1
  set -e
  if grep -qF "$secret" "$log_file"; then
    echo "::error::redaction ($label): the credential reached the log unredacted"
    grep -i 'Denied tools' "$log_file" || cat "$log_file"
    failures=$((failures + 1))
  elif ! grep -qF '***' "$log_file"; then
    echo "::error::redaction ($label): expected a '***' marker in the denied-command sample; log said:"
    grep -i 'Denied tools' "$log_file" || cat "$log_file"
    failures=$((failures + 1))
  else
    echo "OK   <runtime redaction: $label>"
  fi
  rm -f "$fixture" "$output_file" "$log_file"
done

# gha#804: the quota message takes the same path to a PR comment, and the
# door-rejection branch is exactly where the SDK quotes credential context
# (the gha#686 entry in check-credential-shape/NOTES.md records a real one). Built at run time for the
# same reason the cases above are: nothing credential-shaped is committed.
# Both destinations are asserted -- the ::warning:: line in the log and the
# quota_message output -- since the comment is composed from the second.
fixture="$(mktemp)"; output_file="$(mktemp)"; log_file="$(mktemp)"
cat > "$fixture" <<QUOTA_REDACTION_FIXTURE
[
  {"type": "system", "subtype": "init"},
  {"type": "result", "subtype": "error_during_execution", "is_error": true,
   "num_turns": 1, "duration_ms": 900, "total_cost_usd": 0,
   "result": "Invalid Authorization header value: Bearer $_ant was rejected"}
]
QUOTA_REDACTION_FIXTURE
set +e
GITHUB_OUTPUT="$output_file" bash "$check_script" "$fixture" >"$log_file" 2>&1
set -e
# Both quota paths publish the message, so both are pinned: the door case
# above and the mid-run 429 below. Removing `| redact` from either extraction
# alone left the suite green until the second case existed. The assertion
# parses the output the way assert_skip does rather than anchoring on the
# key=value wire form, so moving that write to the delimiter form later would
# not fail it for a reason unrelated to redaction.
fixture_mid="$(mktemp)"; output_mid="$(mktemp)"; log_mid="$(mktemp)"
cat > "$fixture_mid" <<QUOTA_MIDRUN_REDACTION_FIXTURE
[
  {"type": "system", "subtype": "init"},
  {"type": "assistant", "message": {"content": [{"type": "text",
    "text": "Reading the diff before the limit hit."}]}},
  {"type": "result", "subtype": "success", "is_error": true, "api_error_status": 429,
   "num_turns": 7, "duration_ms": 90000, "total_cost_usd": 2.5,
   "result": "Rate limited while sending Bearer $_ant; resets at 10pm (UTC)"}
]
QUOTA_MIDRUN_REDACTION_FIXTURE
set +e
GITHUB_OUTPUT="$output_mid" bash "$check_script" "$fixture_mid" >"$log_mid" 2>&1
set -e
redacted_door="$(sed -n 's/^quota_message=//p' "$output_file" | tail -1)"
redacted_mid="$(sed -n 's/^quota_message=//p' "$output_mid" | tail -1)"
if grep -qF "$_ant" "$log_file" "$output_file" "$log_mid" "$output_mid"; then
  echo "::error::redaction (quota message): the credential reached the log or the quota_message output unredacted"
  failures=$((failures + 1))
elif [[ "$redacted_door" != 'Invalid Authorization header value: Bearer *** was rejected' ]]; then
  echo "::error::redaction (quota message, door): expected the redacted message; got '$redacted_door'"
  failures=$((failures + 1))
elif [[ "$redacted_mid" != 'Rate limited while sending Bearer ***; resets at 10pm (UTC)' ]]; then
  echo "::error::redaction (quota message, mid-run 429): expected the redacted message; got '$redacted_mid'"
  failures=$((failures + 1))
else
  echo "OK   <runtime redaction: quota message (door and mid-run)>"
fi
rm -f "$fixture" "$output_file" "$log_file" "$fixture_mid" "$output_mid" "$log_mid"

# The counterweight. Redaction that ate the diagnostic would pass every
# assertion above while destroying the thing gha#540 added the names for, so
# pin that an ordinary denied command survives untouched.
fixture="$(mktemp)"; output_file="$(mktemp)"; log_file="$(mktemp)"
cat > "$fixture" <<'BENIGN_FIXTURE'
[
  {"type": "system", "subtype": "init"},
  {"type": "assistant", "message": {"content": [{"type": "text",
    "text": "A tool call was denied while fetching the diff."}]}},
  {"type": "result", "subtype": "success", "is_error": false,
   "num_turns": 9, "duration_ms": 60000, "total_cost_usd": 1.5,
   "permission_denials": [
     {"tool_name": "Bash", "tool_use_id": "toolu_1",
      "tool_input": {"command": "gh pr diff 548 --repo Morrison-Lab/gha"}}
   ]}
]
BENIGN_FIXTURE
set +e
GITHUB_OUTPUT="$output_file" bash "$check_script" "$fixture" >"$log_file" 2>&1
set -e
if ! grep -qF 'gh pr diff 548 --repo Morrison-Lab/gha' "$log_file"; then
  echo "::error::redaction over-reached: a benign denied command was altered"
  grep -i 'Denied tools' "$log_file" || cat "$log_file"
  failures=$((failures + 1))
else
  echo "OK   <runtime redaction: benign command survives>"
fi
rm -f "$fixture" "$output_file" "$log_file"

# gha#857 review round 3, finding 4: the expected_verdict table's coverage is a
# claim about a SET, so it is derived rather than asserted in a comment. Every
# fixture declaring a max_verdict_headings ceiling posts more than one verdict
# statement, so each must carry an expectation unless it is the documented
# gha#862 exemption. Without this a later fixture joins the interesting shapes
# and is classified by nobody, which no other assertion here can see.
#
# The ceiling set is a sound PROXY for the multi-statement population rather
# than that population itself: every fixture declaring a ceiling posts more than
# one statement, but a fixture posting one authored heading beside a label-form
# verdict statement also carries two and needs no ceiling, so the check cannot
# see it. Measured, exactly two fixtures are of that shape --
# verdict-split-across-blocks.json and verdict-redrafted-thrice.json -- and the
# first is in the table by hand as the compensating control. The second is
# deliberately not added: its tail CONFIRMS the draft rather than retracting it,
# so payload and prose agree and it would discriminate nothing -- the same
# reason the agreeing-verdict fixtures elsewhere in this table are controls
# rather than the interesting cases. An earlier revision
# named verdict-label-block-before-kept-draft.json instead, which posts two
# authored headings and is therefore INSIDE the derived population, so the
# control it claimed did not exist (round 5, finding 3).
declare -A verdict_coverage_exempt=()
coverage_gaps=0
for fixture in "${!max_verdict_headings[@]}"; do
  if [[ -z "${expected_verdict[$fixture]:-}" && -z "${verdict_coverage_exempt[$fixture]:-}" ]]; then
    echo "::error::$fixture posts more than one verdict statement but has no expected_verdict entry" >&2
    coverage_gaps=$((coverage_gaps + 1))
  fi
done
# Counted and worded separately from fixture failures, rather than folded into
# them: with a gap present the summary read "1 of 59 fixture(s) did not behave as
# expected" when no fixture had misbehaved at all -- the same self-contradicting
# message this suite deliberately fixed for the empty-post case (round 5,
# finding 11).
if [[ "$coverage_gaps" -gt 0 ]]; then
  echo "::error::$coverage_gaps ceiling-declaring fixture(s) carry no expected_verdict entry"
fi
# The counts PARTITION the population named, so classified + exempt equals it.
# Reporting the whole table's size here made the two sum past the population,
# because the table also carries single-statement controls (round 4, finding 4).
classified_in_population=0
for fixture in "${!max_verdict_headings[@]}"; do
  [[ -n "${expected_verdict[$fixture]:-}" ]] && classified_in_population=$((classified_in_population + 1))
done
echo "Checked verdict coverage over ${#max_verdict_headings[@]} ceiling-declaring fixture(s): $classified_in_population classified, ${#verdict_coverage_exempt[@]} exempt; plus $(( ${#expected_verdict[@]} - classified_in_population )) further fixture(s) classified outside that population."

if [[ "$failures" -gt 0 ]]; then
  echo "::error::$failures of ${#expected[@]} fixture(s) did not behave as expected"
fi
if [[ "$failures" -gt 0 || "$coverage_gaps" -gt 0 ]]; then
  exit 1
fi
echo "All ${#expected[@]} fixtures behaved as expected."
