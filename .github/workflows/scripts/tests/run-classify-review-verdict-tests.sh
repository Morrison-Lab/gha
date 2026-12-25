#!/usr/bin/env bash
# Offline unit tests for classify-review-verdict.sh (gha#767).
#
# Usage: run-classify-review-verdict-tests.sh
set -euo pipefail

SCRIPTS_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CLASSIFIER="$SCRIPTS_DIR/classify-review-verdict.sh"

if [[ ! -x "$CLASSIFIER" && ! -f "$CLASSIFIER" ]]; then
  echo "Error: $CLASSIFIER not found." >&2
  exit 1
fi

passed=0
failed=0

run_test() {
  local name="$1"
  local review_text="$2"
  local expected_clean="$3"
  local expected_verdict="$4"
  local unreviewed="${5:-0}"
  local head_sha="${6:-}"
  # The workflow's computed unreviewed SHAs, space-separated (gha#2871).
  local range_shas="${7:-}"

  local tmp_file
  tmp_file="$(mktemp)"
  printf '%s' "$review_text" > "$tmp_file"

  local out_file
  out_file="$(mktemp)"

  UNREVIEWED_SHAS="$range_shas" GITHUB_OUTPUT="$out_file" bash "$CLASSIFIER" "$tmp_file" "$unreviewed" "$head_sha" > /dev/null

  local actual_clean
  actual_clean="$(grep -E '^clean=' "$out_file" | cut -d= -f2 || true)"
  local actual_verdict
  actual_verdict="$(grep -E '^verdict=' "$out_file" | cut -d= -f2 || true)"

  rm -f "$tmp_file" "$out_file"

  if [[ "$actual_clean" == "$expected_clean" && "$actual_verdict" == "$expected_verdict" ]]; then
    (( passed++ )) || true
  else
    echo "FAIL: $name (expected clean=$expected_clean verdict=$expected_verdict, got clean=$actual_clean verdict=$actual_verdict)" >&2
    (( failed++ )) || true
  fi
}

echo "Running classify-review-verdict tests..."

# Test 1: Standard Ready for merge
run_test "Standard Ready for merge" \
"## Code Review

Everything looks good.

### Verdict

**Ready for merge** — no blocking findings." \
"true" "ready-for-merge"

# Test 1b: the prompt's clean label since gha#2386, with no payload
run_test "Standard No blocking issues" \
"## Code Review

### Verdict

**No blocking issues**" \
"true" "ready-for-merge"

# Test 2: Ready for merge with trailing period
run_test "Ready for merge with period" \
"## Code Review

### Verdict

**Ready for merge.**" \
"true" "ready-for-merge"

# Test 3: Ready for merge plain text
run_test "Ready for merge plain text" \
"### Verdict

Ready for merge" \
"true" "ready-for-merge"

# Test 4: Verdict: Ready for merge (label style)
run_test "Verdict label style" \
"## Review

**Verdict:** Ready for merge." \
"true" "ready-for-merge"

# Test 5: Clean verdict
run_test "Clean verdict" \
"### Verdict

**Clean** — diff verified." \
"true" "clean"

# Test 6: Approved verdict
run_test "Approved verdict" \
"### Verdict

**Approved**" \
"true" "approved"

# Test 7: Needs more work
run_test "Needs more work" \
"## Findings
- foo.py:10 bug

### Verdict

**Needs more work** — one actionable bug." \
"false" "needs-more-work"

# Test 8: Changes requested
run_test "Changes requested" \
"### Verdict

**Changes requested**" \
"false" "changes-requested"

# Test 9: Blocked on human review
run_test "Blocked verdict" \
"### Verdict

**Blocked on human review**" \
"false" "blocked"

# Test 10: Impasse / Deadlock
run_test "Impasse verdict" \
"### Verdict

**Impasse** — deadlock between agent suggestions." \
"false" "impasse"

# Test 11: Ready for merge citing past Needs more work
run_test "Ready for merge citing past round" \
"## Review

In round 1 I gave a **Needs more work** verdict. All concerns are now fixed.

### Verdict

**Ready for merge** — all prior findings resolved." \
"true" "ready-for-merge"

# Test 12: Empty file
run_test "Empty review file" \
"" \
"false" "no-output"

# Test 13: Whitespace only
run_test "Whitespace review file" \
"   
   
" \
"false" "no-output"

# Test 14: Review with no verdict header
run_test "No verdict header" \
"## Code Review

Looks okay I guess." \
"false" "no-verdict"

# Test 15: Unrecognized verdict
run_test "Unrecognized verdict" \
"### Verdict

Maybe later" \
"false" "unrecognized"

# Test 16: Fixture text: genuine finished review
run_test "Fixture: genuine finished review" \
"## Code review

No blocking issues found — the diff is small and self-contained.

### Verdict

**Ready for merge.**" \
"true" "ready-for-merge"

# Test 17: Fixture text: verdict-label-format
run_test "Fixture: verdict label format" \
"## Code review

No blocking issues found.

**Verdict:** Ready for merge." \
"true" "ready-for-merge"

# Test 18: Fixture text: verdict-split-across-blocks
run_test "Fixture: verdict split across blocks" \
"## Review of the diff

The frobnicator rename is sound; the boundary case at line 42 is handled by the new guard, and the docs match the shipped behavior.

### Verdict
Ready for merge - no blocking findings.

One follow-up: the instrument re-run also exits 0, so no check has failed (verified above). My verdict stands unchanged:

Verdict: Ready for merge.

**Stopping Point**: Clean stopping point reached -- review posted." \
"true" "ready-for-merge"

# Test 19: Fixture text: verdict-via-gh-comment-heredoc
run_test "Fixture: verdict via gh comment heredoc (Needs more work)" \
"## Code review

One real finding on line 12.

### Verdict

**Needs more work**" \
"false" "needs-more-work"

# Test 20: Fixture text: quota-exhausted-midrun-with-verdict
run_test "Fixture: quota exhausted midrun with verdict" \
"### Verdict

**Ready for merge** — no blocking findings." \
"true" "ready-for-merge"

# Test 21: Quoting prior round Needs more work before current Ready for merge verdict
run_test "Quoting prior round Needs more work before Ready for merge" \
"## Code review
The most recent review already covered this diff.
**Verdict:** Needs more work — citing a missing null check on line 42.
That issue has since been fixed in the latest commit.

### Verdict

**Ready for merge** — no blocking findings remain." \
"true" "ready-for-merge"

# Test 22: Quoting prior round Ready for merge before current Needs more work verdict
run_test "Quoting prior round Ready for merge before Needs more work" \
"## Code review
**Verdict:** Ready for merge (prior round).
A new commit introduced a regression at line 88.

### Verdict

**Needs more work** — regression on line 88." \
"false" "needs-more-work"

# Test 23: Trailing sentence starting with Verdict after real verdict section
run_test "Trailing prose starting with Verdict after real verdict section" \
"## Code review

### Verdict

**Ready for merge** — no blocking findings.

Verdict stability across reruns was also checked and confirmed consistent." \
"true" "ready-for-merge"

# Test 24: Trailing commit SHA line after real verdict section
run_test "Trailing Reviewed commit line after real verdict section" \
"## Code review

### Verdict

**Ready for merge** — all checks pass.

Reviewed commit: 1234567890abcdef" \
"true" "ready-for-merge"

# Test 25: Summary sentence before Blocked status line
run_test "Summary sentence before Blocked status line" \
"## Code review

### Verdict

No actionable findings from my review.

Blocked on human review pending a policy decision on scope." \
"false" "blocked"

# Test 26: Prose mentioning Needs more work before real bold Ready for merge status line
run_test "Prose mentioning Needs more work before bold Ready for merge" \
"## Code review

### Verdict

The security concern I raised in the previous round would normally mean Needs more work, but that was already fixed in the latest commit.

**Ready for merge.**" \
"true" "ready-for-merge"

# Test 27: Compound sentence with No actionable findings and blocked
run_test "Compound sentence with No actionable findings and blocked" \
"## Code review

### Verdict

No actionable findings from code review, but this PR is currently blocked pending a human decision." \
"false" "blocked"

# Test 28: Bold Ready for merge followed by unbolded Needs more work correction
run_test "Bold Ready for merge followed by unbolded Needs more work correction" \
"### Verdict

**Ready for merge** — as of my last look.

Wait, I just noticed the tests are still failing, so this actually needs more work." \
"false" "needs-more-work"

# Test 29: Unbolded historical Needs more work followed by unbolded Ready for merge
run_test "Unbolded historical Needs more work followed by unbolded Ready for merge" \
"### Verdict

The prior round said this needs more work, citing line 42. That's since been fixed.

Ready for merge — all clear now." \
"true" "ready-for-merge"

# Test 30: Bold Needs more work followed by unbolded approved
run_test "Bold Needs more work followed by unbolded approved" \
"### Verdict

**Needs more work** — citing missing tests.

Actually, tests were added in the latest commit, so this is approved." \
"true" "approved"

# Test 31: Unbolded Changes requested followed by unbolded clean
run_test "Unbolded Changes requested followed by unbolded clean" \
"### Verdict

Changes requested on line 12.

Update: line 12 fixed. Clean." \
"true" "clean"

# Test 32: Unbolded Ready for merge followed by unbolded changes requested
run_test "Unbolded Ready for merge followed by unbolded changes requested" \
"### Verdict

Ready for merge.

Wait, changes requested." \
"false" "changes-requested"

# Test 33: Compound sentence with blocked followed by ready for merge
run_test "Compound sentence with blocked followed by ready for merge" \
"### Verdict

Although the previous review was blocked, this revision is now ready for merge." \
"true" "ready-for-merge"

# Test 34: Negated ready for merge (Not ready for merge)
run_test "Not ready for merge" \
"### Verdict

Not ready for merge." \
"false" "needs-more-work"

# Test 35: Negated approved (This change is not approved)
run_test "Not approved" \
"### Verdict

This change is not approved." \
"false" "rejected"

# Test 36: Negated clean (The tree is not clean)
run_test "Not clean" \
"### Verdict

The tree is not clean." \
"false" "needs-more-work"

# Test 37: Negated ready to merge (Not ready to merge yet)
run_test "Not ready to merge yet" \
"### Verdict

Not ready to merge yet -- see findings below." \
"false" "needs-more-work"

# Test 38: Incidental passed describing CI results after Needs more work
run_test "Incidental passed describing CI results after Needs more work" \
"### Verdict

This needs more work on line 10. Unrelated: the CI suite passed." \
"false" "needs-more-work"

# Test 39: Never approved
run_test "Never approved" \
"### Verdict

Never approved pending refactoring." \
"false" "rejected"

# Test 40: Negated clean followed by later approved
run_test "Negated clean followed by later approved" \
"### Verdict

Although the working tree was initially not clean, this hotfix is approved." \
"true" "approved"

# Test 41: Bold Passed standalone verdict
run_test "Bold Passed standalone verdict" \
"### Verdict

**Passed** — all criteria met." \
"true" "ready-for-merge"

# Test 42: Not ready followed by ready for merge resolution
run_test "Not ready followed by ready for merge resolution" \
"### Verdict

Initially not ready, but with latest fixes, ready for merge." \
"true" "ready-for-merge"

# Test 43: Contraction isn't ready for merge
run_test "Contraction isn't ready for merge" \
"### Verdict

This isn't ready for merge -- there's still a data race in the new goroutine." \
"false" "needs-more-work"

# Test 44: Contraction isn't clean
run_test "Contraction isn't clean" \
"### Verdict

Honestly, this isn't clean -- there's a leftover debug print on line 9." \
"false" "needs-more-work"

# Test 45: Contraction wasn't approved
run_test "Contraction wasn't approved" \
"### Verdict

This wasn't approved by the security team, pending further review." \
"false" "rejected"

# Test 46: Contraction can't be approved
run_test "Contraction can't be approved" \
"### Verdict

This can't be approved yet given the failing test suite." \
"false" "rejected"

# Test 47: Contraction doesn't look ready
run_test "Contraction doesn't look ready" \
"### Verdict

This doesn't look ready to merge." \
"false" "needs-more-work"

# Test 48: Negated blocking phrase with not blocked
run_test "Negated blocking phrase with not blocked" \
"### Verdict

Ready for merge, not blocked." \
"true" "ready-for-merge"

# Test 49: Negated blocking phrase with never rejected
run_test "Negated blocking phrase with never rejected" \
"### Verdict

This PR was never rejected." \
"true" "ready-for-merge"

# Test 50: Contraction isn't blocked
run_test "Contraction isn't blocked" \
"### Verdict

This isn't blocked, ready for merge." \
"true" "ready-for-merge"

# Test 51: Bold emphasis wrapped around negation word (not ready for merge)
run_test "Bold emphasis wrapped around negation word" \
"### Verdict

This is **not** ready for merge." \
"false" "needs-more-work"

# Test 52: Italic emphasis wrapped around negation word (not approved)
run_test "Italic emphasis wrapped around negation word" \
"### Verdict

*not* approved" \
"false" "rejected"

# Test 53: Underscore emphasis wrapped around negation word (not clean)
run_test "Underscore emphasis wrapped around negation word" \
"### Verdict

_not_ clean" \
"false" "needs-more-work"

# Test 54: Double underscore emphasis around never approved
run_test "Double underscore emphasis around never approved" \
"### Verdict

__never__ approved" \
"false" "rejected"

# Test 55: No longer blocked
run_test "No longer blocked" \
"### Verdict

No longer blocked." \
"true" "ready-for-merge"

# Test 56: No longer needs more work
run_test "No longer needs more work" \
"### Verdict

This PR no longer needs more work." \
"true" "ready-for-merge"

# Test 57: No longer approved
run_test "No longer approved" \
"### Verdict

This PR is no longer approved after the regression." \
"false" "rejected"

# Test 58: No longer ready for merge
run_test "No longer ready for merge" \
"### Verdict

This is no longer ready for merge given the new failing test." \
"false" "needs-more-work"

# Test 59: No longer clean
run_test "No longer clean" \
"### Verdict

This PR is no longer clean; a regression was introduced." \
"false" "needs-more-work"

# Test 60: Not quite ready to merge
run_test "Not quite ready to merge" \
"### Verdict

Not quite ready to merge -- one issue remains." \
"false" "needs-more-work"

# Test 61: Not fully approved
run_test "Not fully approved" \
"### Verdict

Not fully approved; see the note on line 20." \
"false" "rejected"

# Test 62: Not really clean
run_test "Not really clean" \
"### Verdict

Not really clean given the leftover debug code." \
"false" "needs-more-work"

# Test 63: Comma parenthetical after negator (not, in my honest opinion, ready for merge)
run_test "Comma parenthetical after negator (not, in my honest opinion, ready for merge)" \
"### Verdict

This is not, in my honest opinion, ready for merge." \
"false" "needs-more-work"

# Test 64: Comma parenthetical with long hedge (not, after a very careful and thorough review, approved)
run_test "Comma parenthetical with long hedge (not, after a very careful and thorough review, approved)" \
"### Verdict

This PR is not, after a very careful and thorough review, approved." \
"false" "rejected"

# Test 65: No longer with comma parenthetical (no longer, in any sense, clean)
run_test "No longer with comma parenthetical (no longer, in any sense, clean)" \
"### Verdict

Given the regression, this is no longer, in any sense, clean." \
"false" "needs-more-work"

# Test 66: Negator followed by however (not, however, ready for merge)
run_test "Negator followed by however (not, however, ready for merge)" \
"### Verdict

This is not, however, ready for merge." \
"false" "needs-more-work"

# Test 67: 4-word gap without punctuation (not currently under any circumstances ready for merge)
run_test "4-word gap without punctuation (not currently under any circumstances ready for merge)" \
"### Verdict

This is not currently under any circumstances ready for merge." \
"false" "needs-more-work"

# Test 68: Parenthetical with concessive word (not, although it looks fine on the surface, ready for merge)
run_test "Parenthetical with concessive word (not, although it looks fine on the surface, ready for merge)" \
"### Verdict

This is not, although it looks fine on the surface, ready for merge." \
"false" "needs-more-work"

# Test 69: No longer with concessive word parenthetical (no longer, although once true, blocked)
run_test "No longer with concessive word parenthetical (no longer, although once true, blocked)" \
"### Verdict

This PR is no longer, although once true, blocked." \
"true" "ready-for-merge"

# Test 70: 7+ word gap without punctuation (not by any reasonable measure or standard currently ready for merge)
run_test "7+ word gap without punctuation (not by any reasonable measure or standard currently ready for merge)" \
"### Verdict

This is not by any reasonable measure or standard currently ready for merge." \
"false" "needs-more-work"

# Test 71: 7+ word gap without punctuation for clean (not under any possible definition or metric clean)
run_test "7+ word gap without punctuation for clean (not under any possible definition or metric clean)" \
"### Verdict

This is not under any possible definition or metric clean." \
"false" "needs-more-work"

# Test 72: Parentheses delimiter (not (yet) ready for merge)
run_test "Parentheses delimiter (not (yet) ready for merge)" \
"### Verdict

This is not (yet) ready for merge." \
"false" "needs-more-work"

# Test 73: Parentheses delimiter (not (yet) approved)
run_test "Parentheses delimiter (not (yet) approved)" \
"### Verdict

This PR is not (yet) approved." \
"false" "rejected"

# Test 74: Em-dash delimiter (not -- at least for now -- ready for merge)
run_test "Em-dash delimiter (not -- at least for now -- ready for merge)" \
"### Verdict

This is not -- at least for now -- ready for merge." \
"false" "needs-more-work"

# Test 75: Semicolon delimiter (not; strictly speaking; ready for merge)
run_test "Semicolon delimiter (not; strictly speaking; ready for merge)" \
"### Verdict

This is not; strictly speaking; ready for merge." \
"false" "needs-more-work"

# Test 76: Independent clause separation with and
run_test "Independent clause separation with and" \
"### Verdict

There is no reason to think the tests were skipped and the reviewer confirms everything is ready for merge." \
"true" "ready-for-merge"

# Test 77: Long natural parenthetical hedge (>60 chars) (not, on balance and after further reflection on the concerns raised earlier in this review, ready for merge)
run_test "Long natural parenthetical hedge (>60 chars)" \
"### Verdict

This is not, on balance and after further reflection on the concerns raised earlier in this review, ready for merge." \
"false" "needs-more-work"

# Test 78: Long unpunctuated hedge (>8 words) without coordinators (not under any conceivable circumstance or criteria ready for merge)
run_test "Long unpunctuated hedge (>8 words) without coordinators" \
"### Verdict

This is not under any conceivable circumstance or criteria ready for merge." \
"false" "needs-more-work"

# Test 79: Colon delimiter (not: by any measure, ready for merge.)
run_test "Colon delimiter (not: by any measure, ready for merge.)" \
"### Verdict

This is not: by any measure, ready for merge." \
"false" "needs-more-work"

# Test 80: Quote delimiter (not \"in any sense\" ready for merge.)
run_test "Quote delimiter (not \"in any sense\" ready for merge.)" \
"### Verdict

This is not \"in any sense\" ready for merge." \
"false" "needs-more-work"

# Test 81: Unmatched single comma (not, in my honest opinion ready for merge.)
run_test "Unmatched single comma (not, in my honest opinion ready for merge.)" \
"### Verdict

This is not, in my honest opinion ready for merge." \
"false" "needs-more-work"

# Test 82: Unmatched single dash (not - in my honest opinion ready for merge.)
run_test "Unmatched single dash (not - in my honest opinion ready for merge.)" \
"### Verdict

This is not - in my honest opinion ready for merge." \
"false" "needs-more-work"

# Test 83: Unmatched single colon (not: in my honest opinion ready for merge.)
run_test "Unmatched single colon (not: in my honest opinion ready for merge.)" \
"### Verdict

This is not: in my honest opinion ready for merge." \
"false" "needs-more-work"

# Test 84: Unmatched single semicolon (not; in my honest opinion ready for merge.)
run_test "Unmatched single semicolon (not; in my honest opinion ready for merge.)" \
"### Verdict

This is not; in my honest opinion ready for merge." \
"false" "needs-more-work"

# Test 85: Delimited hedge containing but (not, but should be once the failing test is fixed, ready for merge)
run_test "Delimited hedge containing but" \
"### Verdict

This PR is not, but should be once the failing test is fixed, ready for merge." \
"false" "needs-more-work"

# Test 86: Delimited hedge containing whereas (not, whereas prior PRs were, approved)
run_test "Delimited hedge containing whereas" \
"### Verdict

This PR is not, whereas prior PRs were, approved." \
"false" "rejected"

# Test 87: Not yet ready for merge
run_test "Not yet ready for merge" \
"### Verdict

This is not yet ready for merge." \
"false" "needs-more-work"

# Test 88: Not yet approved
run_test "Not yet approved" \
"### Verdict

This is not yet approved." \
"false" "rejected"

# Test 89: Not yet clean
run_test "Not yet clean" \
"### Verdict

This is not yet clean." \
"false" "needs-more-work"

# Test 90: Adversative however separating negated clause from blocked status
run_test "Adversative however separating negated clause from blocked status" \
"### Verdict

This is not fully reviewed however blocked pending legal sign-off." \
"false" "blocked"

# Test 91: Adversative though separating negated clause from blocked status
run_test "Adversative though separating negated clause from blocked status" \
"### Verdict

This is not fully reviewed though blocked pending legal sign-off." \
"false" "blocked"

# Test 92: Adversative still separating negated clause from blocked status
run_test "Adversative still separating negated clause from blocked status" \
"### Verdict

This is not fully reviewed still blocked pending legal sign-off." \
"false" "blocked"

# Test 93: Adversative nonetheless separating negated clause from blocked status
run_test "Adversative nonetheless separating negated clause from blocked status" \
"### Verdict

This is not fully reviewed nonetheless blocked pending legal sign-off." \
"false" "blocked"

# Test 94: Adversative nevertheless separating negated clause from blocked status
run_test "Adversative nevertheless separating negated clause from blocked status" \
"### Verdict

This is not fully reviewed nevertheless blocked pending legal sign-off." \
"false" "blocked"

# Test 95: Concessive however inside negated positive phrase
run_test "Concessive however inside negated positive phrase" \
"### Verdict

This is not fully addressed however ready for merge." \
"false" "needs-more-work"

# Test 96: Concessive though inside negated positive phrase
run_test "Concessive though inside negated positive phrase" \
"### Verdict

This is not fully addressed though ready for merge." \
"false" "needs-more-work"

# Test 97: Concessive still inside negated positive phrase
run_test "Concessive still inside negated positive phrase" \
"### Verdict

This is not fully addressed still ready for merge." \
"false" "needs-more-work"

# Test 98: Concessive nonetheless inside negated positive phrase
run_test "Concessive nonetheless inside negated positive phrase" \
"### Verdict

This is not fully addressed nonetheless ready for merge." \
"false" "needs-more-work"

# Test 99: Concessive nevertheless inside negated positive phrase
run_test "Concessive nevertheless inside negated positive phrase" \
"### Verdict

This is not fully addressed nevertheless ready for merge." \
"false" "needs-more-work"

# Test 100: Unrelated not clause followed by needs more work without punctuation
run_test "Unrelated not clause followed by needs more work without punctuation" \
"### Verdict

The migration script is not idempotent needs more work." \
"false" "needs-more-work"

# Test 101: Unrelated not clause followed by changes requested without punctuation
run_test "Unrelated not clause followed by changes requested without punctuation" \
"### Verdict

This implementation is not thread safe changes requested." \
"false" "changes-requested"

# Test 102: No changes requested
run_test "No changes requested" \
"### Verdict

No changes requested." \
"true" "ready-for-merge"

# Test 103: No changes required
run_test "No changes required" \
"### Verdict

No changes required." \
"true" "ready-for-merge"

# Test 104: Zero changes requested
run_test "Zero changes requested" \
"### Verdict

Zero changes requested." \
"true" "ready-for-merge"

# Test 105: Without changes requested
run_test "Without changes requested" \
"### Verdict

Without changes requested." \
"true" "ready-for-merge"

# Test 106: Conversational No comma before needs more work
run_test "Conversational No comma before needs more work" \
"### Verdict

No, this PR needs more work." \
"false" "needs-more-work"

# Test 107: Conversational No comma before blocked
run_test "Conversational No comma before blocked" \
"### Verdict

No, unfortunately this is blocked pending legal review." \
"false" "blocked"

# Test 108: Conversational No dash before needs more work
run_test "Conversational No dash before needs more work" \
"### Verdict

No -- this needs more work." \
"false" "needs-more-work"

# Test 109: Conversational No colon before needs more work
run_test "Conversational No colon before needs more work" \
"### Verdict

No: this needs more work." \
"false" "needs-more-work"

# Test 110: Conversational No comma before findings
run_test "Conversational No comma before findings" \
"### Verdict

No, this PR has findings." \
"false" "unrecognized"

# Test 111: Conversational No comma before blocking issues
run_test "Conversational No comma before blocking issues" \
"### Verdict

No, this PR still has blocking issues." \
"false" "unrecognized"

# Test 112: Conversational No comma before blockers
run_test "Conversational No comma before blockers" \
"### Verdict

No, this PR has blockers." \
"false" "unrecognized"

# Test 113: Conversational No dash before findings
run_test "Conversational No dash before findings" \
"### Verdict

No -- there are still findings that need addressing." \
"false" "unrecognized"

# Test 114: Conversational No comma before changes requested
run_test "Conversational No comma before changes requested" \
"### Verdict

No, changes requested here." \
"false" "changes-requested"

# gha#819: the structured review-data payload sits AFTER the verdict heading,
# and the scan is last-match-wins, so one finding word in its JSON prose used
# to override an approving verdict. Measured on gha#811, where
# "concurrency-deadlock audit" inside holistic_assessment scored the review
# `impasse` and failed require-clean-verdict. Both payload spellings this repo
# emits are covered, plus the negative control: a fence is not a blanket
# excuse to ignore text, so a verdict stated only outside one still counts,
# and an unclosed fence must not swallow a later verdict line that precedes it.
run_test "Payload in an HTML comment does not override the verdict" \
"### Verdict

**Ready for merge.**

<!-- review-data:
{\"verdict\": \"CLEAN\", \"holistic_assessment\": \"The concurrency-deadlock audit is sound.\"}
-->" \
"true" "ready-for-merge"

run_test "Payload in a json fence does not override the verdict" \
"### Verdict

**Ready for merge.**

\`\`\`json
{\"verdict\": \"CLEAN\", \"note\": \"the deadlock fix is correct; nothing is blocked\"}
\`\`\`" \
"true" "ready-for-merge"

run_test "A single-line HTML comment is skipped without swallowing the rest" \
"### Verdict

<!-- generated by the reviewer -->
**Ready for merge.**" \
"true" "ready-for-merge"

run_test "A real non-clean verdict outside any payload still counts" \
"### Verdict

**Needs more work.**

<!-- review-data:
{\"verdict\": \"NOT_CLEAN\"}
-->" \
"false" "needs-more-work"

run_test "A tilde-fenced payload does not override the verdict" \
"### Verdict

**Ready for merge.**

~~~
the change is blocked on nothing
~~~" \
"true" "ready-for-merge"

# gha#819 review. Each of these fails against an earlier draft of the fix.
run_test "A verdict heading inside a fence does not win over the real one" \
"### Verdict

**Ready for merge.**

\`\`\`
### Verdict
blocked
\`\`\`" \
"true" "ready-for-merge"

run_test "An inline comment on the verdict line keeps the verdict" \
"### Verdict

**Ready for merge.** <!-- run 123 -->" \
"true" "ready-for-merge"

run_test "A second opener after a closed comment span is still excluded" \
"### Verdict

**Ready for merge.** <!-- a --> tail <!-- review-data:
{\"note\": \"impasse\"}
-->" \
"true" "ready-for-merge"

run_test "Tildes do not close a backtick fence" \
"### Verdict

**Ready for merge.**

\`\`\`
~~~
blocked
\`\`\`" \
"true" "ready-for-merge"

run_test "A shorter run does not close a longer fence" \
"### Verdict

**Ready for merge.**

\`\`\`\`
\`\`\`
rejected
\`\`\`\`" \
"true" "ready-for-merge"

# gha#819 review round 2.
run_test "A comment on the fence opener line does not defeat the fence" \
"### Verdict

**Ready for merge.**

\`\`\`json <!-- x
-->
{\"note\": \"blocked\"}
\`\`\`" \
"true" "ready-for-merge"

run_test "An excised comment span does not fabricate a word boundary" \
"### Verdict

**Ready for<!-- x -->merge.**" \
"false" "unrecognized"

run_test "An empty comment terminates rather than swallowing the rest" \
"### Verdict

**Ready for merge.** <!-->
blocked" \
"false" "blocked"

# --- gha#827: inline code spans are quoted strings, not verdict statements ---
#
# The first case is the measured failure verbatim (Morrison-Lab/ai-config#3154,
# run 33832648873): a backticked identifier after the verdict heading was
# normalised to "NOT CLEAN" and, under last-match-wins, outranked the approving
# line above it. Confirmed to report clean=false verdict=needs-more-work against
# the pre-fix script.
run_test "A backticked NOT_CLEAN after the verdict does not flip it" \
"### Verdict

**Ready for merge**

\`check-pr-fully-clean.py\` reports \`NOT_CLEAN\`, but every blocker is one of the two non-content categories." \
"true" "ready-for-merge"

# The bare identifier, with no backticks at all. This is the strip_emphasis
# half of the fix rather than the code-span half, so it fails if only the span
# pass is added.
run_test "A bare NOT_CLEAN identifier is one token, not a negation" \
"### Verdict

**Ready for merge**

The instrument printed NOT_CLEAN for a base-currency reason only." \
"true" "ready-for-merge"

# The span pass must not INVENT a verdict by closing neighbours up: deleting
# the span outright turns this into "no findings", which the negated-negative
# pattern reads as affirmatively clean. The placeholder is what prevents it.
run_test "A code span between a negator and its target does not fabricate a match" \
"### Verdict

Needs more work: no \`--fail-under\` findings threshold is configured." \
"false" "needs-more-work"

# A closing run must be exactly as long as the opener, so a SINGLE tick inside
# a double-tick span does not close it. The span must therefore contain a
# nested single-tick pair: a plain ``NOT_CLEAN`` fixture passes under a
# close-on-any-run mutation too, because its first following run is already the
# real closer, so it discriminates nothing.
#
# Confirmed: replacing the run-length test with an unconditional close scores
# this clean=true verdict=clean rather than ready-for-merge, because the span
# collapses to nothing and the bare words "not clean" survive into the scan.
run_test "A single tick inside a double-tick span does not close it" \
"### Verdict

**Ready for merge**

The report says \`\` \`not clean\` \`\` only for a base-currency reason." \
"true" "ready-for-merge"

# An unclosed run is left alone rather than swallowing the rest of the review,
# so a real finding after it is still scored.
run_test "An unclosed backtick run does not swallow a later finding" \
"### Verdict

**Ready for merge**

Note the stray \` tick here.
Changes requested on the second pass." \
"false" "changes-requested"

# A heading inside a multi-line span is not a verdict heading. The quoted
# heading must come AFTER the real one, or the case discriminates nothing: with
# span stripping removed the LAST heading still has to be the quoted one for
# last_idx to land in the wrong place. An earlier revision put it first and
# passed with strip_code_spans deleted entirely.
#
# Newline preservation is a separate, unpinned invariant: three fixtures were
# tried against a mutation dropping it and none distinguished them, because the
# output is re-split immediately afterwards. See the note in
# classify-review-verdict.sh.
run_test "A verdict heading inside a multi-line code span does not win" \
"### Verdict

**Ready for merge**

Quoting the shape: \`\` a
### Verdict
b \`\` for reference." \
"true" "ready-for-merge"

# --- gha#827 review: a code span must not cross a blank line ---
#
# A code span is inline content, so CommonMark ends it at the paragraph break.
# Scanning the document as one flat string paired two unrelated stray backticks
# in different paragraphs and blanked everything between them, the real verdict
# heading included. Confirmed to score clean=false verdict=no-verdict before
# the block split was added.
run_test "Stray backticks in separate paragraphs do not pair into a span" \
"A note about the \`foo flag.

### Verdict

**Ready for merge**

See the \`bar setting." \
"true" "ready-for-merge"

# --- gha#827 review: \b before positive_targets ---
#
# pos_gap_pattern ends in \s* and repeats \w+, so without a leading boundary
# the regex backtracks inside a word: "already" splits into the gap word "al"
# plus the target "ready". Distinct root cause from the span blanking -- no
# backticks and no underscore are involved. Confirmed to score
# clean=false verdict=needs-more-work against origin/main.
run_test "The word already does not supply a 'ready' target to a negator" \
"### Verdict

**Ready for merge**

The base was not already current, so I updated it." \
"true" "ready-for-merge"

# A genuine blocking statement in ordinary prose after the verdict still wins.
# Without this, a fix that simply stopped scanning post-verdict prose would
# pass every case above.
run_test "A real rejection in prose after the verdict still wins" \
"### Verdict

**Ready for merge**

On reflection this is blocked until the migration lands." \
"false" "blocked"

# --- gha#827 review: a real NUL byte must not flip a rejection to clean ---
#
# strip_emphasis protects an intra-word underscore with a NUL sentinel and
# swaps it back afterwards, and that swap cannot tell its own sentinel from a
# NUL already present in the text. Before the read-time scrub, a real NUL
# became an underscore, merged "needs<NUL>more" into one \w-class token, and
# scored a genuine rejection ready-for-merge -- the false-CLEAN direction,
# which bypasses require-clean-verdict on a review that said the opposite.
#
# This cannot go through run_test: a bash variable cannot hold a NUL byte, so
# the fixture is written with printf's octal escape instead. The paired control
# is the same body with a space, which must reach the same verdict -- without
# it the case would pass on a script that simply failed to parse the fixture.
run_nul_test() {
  local name="$1" sep="$2" expected_clean="$3" expected_verdict="$4"
  local tmp_file out_file
  tmp_file="$(mktemp)"
  out_file="$(mktemp)"
  printf '### Verdict\n\n**Ready for merge**\n\nOn reflection this needs%bmore work.\n' \
    "$sep" > "$tmp_file"
  GITHUB_OUTPUT="$out_file" bash "$CLASSIFIER" "$tmp_file" > /dev/null
  local actual_clean actual_verdict
  actual_clean="$(grep -E '^clean=' "$out_file" | cut -d= -f2 || true)"
  actual_verdict="$(grep -E '^verdict=' "$out_file" | cut -d= -f2 || true)"
  rm -f "$tmp_file" "$out_file"
  if [[ "$actual_clean" == "$expected_clean" && "$actual_verdict" == "$expected_verdict" ]]; then
    (( passed++ )) || true
  else
    echo "FAIL: $name (expected clean=$expected_clean verdict=$expected_verdict, got clean=$actual_clean verdict=$actual_verdict)" >&2
    (( failed++ )) || true
  fi
}

run_nul_test "A real NUL byte does not flip a rejection to clean" '\000' \
  "false" "needs-more-work"
run_nul_test "Control: the same body with a space is also a rejection" ' ' \
  "false" "needs-more-work"

# --- gha#845: read the review-data payload's own verdict field first ---
#
# The structured review-data payload states its own verdict directly, and a
# machine reader should trust that field rather than re-derive it from the
# prose triage-exemption wording (which the anchored "No action" rule below
# also covers on its own). Measured on sparta#1547 (a scheduled, trivial
# baseline-refresh PR): the review body's "### Verdict" section read "No
# action -- ... does not need code review", which matched none of the old
# clean_kw phrases and scored unrecognized, even though the same comment's
# review-data payload already said "verdict": "CLEAN".
run_test "sparta#1547 shape: payload CLEAN wins even with unfamiliar prose" \
"### Verdict

**No action -- automated, trivial PR that does not need code review** (scheduled benchmark-baseline refresh with no code/behavior change).

<details>
<summary>Review data</summary>

<!-- review-data: {\"schema_version\":\"1.1\",\"reviewer\":\"claude\",\"commit_sha\":\"abc\",\"verdict\":\"CLEAN\",\"findings\":[]} -->

\`\`\`json
{\"schema_version\": \"1.1\", \"reviewer\": \"claude\", \"commit_sha\": \"abc\", \"verdict\": \"CLEAN\", \"findings\": []}
\`\`\`

</details>

Reviewed commit: abc" \
"true" "ready-for-merge"

# Same prose, no review-data block at all: this must classify clean on the
# prose scan alone, independent of the payload fast path above. It passes
# via the line-anchored no_action_anchor check (content_lines[0] starts
# with "no action"), not via "does not need (code )?review" -- that phrase
# was considered and deliberately not added to clean_kw (gha#845 review,
# finding 4, above).
run_test "Triage-exemption prose alone matches the anchored no-action rule" \
"### Verdict

**No action -- automated, trivial PR that does not need code review** (scheduled benchmark-baseline refresh with no code/behavior change)." \
"true" "ready-for-merge"

# The payload wins even when the prose disagrees with it -- e.g. a stale
# caption left over from editing, or prose written before the payload was
# regenerated.
run_test "Payload NOT_CLEAN overrides prose that reads Ready for merge" \
"### Verdict

**Ready for merge**

<!-- review-data: {\"schema_version\":\"1.1\",\"verdict\":\"NOT_CLEAN\"} -->" \
"false" "needs-more-work"

# A malformed payload (not valid JSON) is not a source of truth, so this
# falls back to the ordinary prose scan, same as no payload at all.
run_test "Malformed review-data JSON falls back to the prose scan" \
"### Verdict

**Ready for merge**

<!-- review-data: {this is not json} -->" \
"true" "ready-for-merge"

# A payload with a schema_version but a verdict value that is neither CLEAN
# nor NOT_CLEAN is not authoritative either, so this also falls back to the
# prose scan.
run_test "Payload verdict outside CLEAN/NOT_CLEAN falls back to the prose scan" \
"### Verdict

**Needs more work**

<!-- review-data: {\"schema_version\":\"1.1\",\"verdict\":\"UNKNOWN\"} -->" \
"false" "needs-more-work"

# gha#845 review, finding 4: "does not need (code) review" was removed from
# clean_kw entirely (it has no fixed position in the template, so no anchor
# rules out it appearing in ordinary explanatory prose after a rejection --
# see the "changes requested" cases below). This test still passes, but no
# longer via that removed keyword: its body already STARTS with "No
# action", so the line-anchored no_action_anchor check (applied only to
# content_lines[0], the verdict line itself) is what now classifies it
# clean. Contractions are expanded before that check runs, so the
# contracted "doesn't" form is unaffected either way.
run_test "Contracted does not need code review still matches" \
"### Verdict

**No action, doesn't need code review.**" \
"true" "ready-for-merge"

# --- gha#845 review: payload trusted from a blockquoted or fenced quote ---
#
# The payload scan used to search the raw, unstripped review text, so a
# `<!-- review-data: ... -->` comment someone was merely QUOTING -- inside a
# `> ...` blockquote, or inside a fenced code block -- was trusted as the
# live verdict even though the prose verdict said otherwise. Finding 1.
run_test "A blockquoted stale CLEAN payload does not override Needs more work" \
"### Verdict

**Needs more work** -- one issue remains.

> Earlier this said:
> <!-- review-data: {\"schema_version\":\"1.1\",\"verdict\":\"CLEAN\"} -->" \
"false" "needs-more-work"

run_test "A fenced stale CLEAN payload does not override Needs more work" \
"### Verdict

**Needs more work** -- one issue remains.

\`\`\`
<!-- review-data: {\"schema_version\":\"1.1\",\"verdict\":\"CLEAN\"} -->
\`\`\`" \
"false" "needs-more-work"

# --- gha#845 third review, finding 1: a quoted heading/keyword wins the ---
# --- prose scan, not only the payload scan above ---
#
# The two blockquote tests just above cover the review-data PAYLOAD scan,
# which already blanked blockquoted lines before this PR. strip_machine_payloads
# did not, so a blockquoted `> ### Verdict` heading still matched
# header_regex (its third alternative allows a leading `>` in
# `[ \t>*_#-]*`), moved last_idx to the quote, and a blockquoted
# `> **Ready for merge**` after it then read as content_lines[0] and matched
# clean_kw regardless of the leading `>` (`\bready\s+for\s+merge\b` does not
# care what precedes it). Reproduced against the pre-fix script (52b7ad0):
# this exact body classified clean=true verdict=ready-for-merge although its
# own (unquoted) verdict says Needs more work.
run_test "A blockquoted Ready-for-merge citation does not override Needs more work" \
"### Verdict

**Needs more work** -- one issue remains.

> Earlier this said:
> ### Verdict
> **Ready for merge**" \
"false" "needs-more-work"

# Mirror of the test above: the body's own verdict is Ready for merge, and
# what is quoted is an earlier Needs more work. Reproduced against 52b7ad0:
# this body classified clean=false verdict=needs-more-work.
run_test "A blockquoted Needs-more-work citation does not override Ready for merge" \
"### Verdict

**Ready for merge**

> Earlier this said:
> ### Verdict
> **Needs more work**" \
"true" "ready-for-merge"

# gha#845 review, finding 2: the JSON body used to be captured with a
# non-greedy `(.*?)\s*-->` regex, which cannot tell a "-->" INSIDE a JSON
# string value from the marker's own closing delimiter and truncates there.
# A NOT_CLEAN payload whose "note" field contains the three characters
# "-->" produced invalid JSON that way, fell back to the prose scan, and
# read "Ready for merge" from the surrounding text -- silently discarding
# an explicit NOT_CLEAN. json.JSONDecoder().raw_decode parses exactly one
# JSON value regardless of what its strings contain, so this now stays
# NOT_CLEAN.
run_test "NOT_CLEAN payload with a literal --> inside a JSON string still wins" \
"### Verdict

**Ready for merge.**

<!-- review-data: {\"schema_version\":\"1.1\",\"verdict\":\"NOT_CLEAN\",\"note\":\"see --> for details\"} -->" \
"false" "needs-more-work"

# gha#845 review, finding 3: a CLEAN verdict with a non-empty findings array
# is internally inconsistent and must not be trusted as a fast path -- fall
# through to the prose scan instead of inventing a NOT_CLEAN this code never
# observed.
run_test "CLEAN payload with non-empty findings falls back to the prose scan" \
"### Verdict

**Needs more work** -- see findings.

<!-- review-data: {\"schema_version\":\"1.1\",\"verdict\":\"CLEAN\",\"findings\":[{\"file\":\"foo.py\",\"note\":\"bug\"}]} -->" \
"false" "needs-more-work"

# --- gha#845 review, finding 4: the old bare (unanchored) "no action" ---
#
# "no\s+action" used to be a plain clean_kw alternative, scanned against
# EVERY content line, so it matched ordinary prose that has nothing to do
# with the verdict -- and because the scan is last-line-wins, a later such
# sentence overrode a real, earlier rejection. The fix restricts the check
# to content_lines[0] (the verdict line itself), so a later explanatory
# sentence that merely starts with the words "no action" no longer counts.
run_test "'No action has been taken' after Changes requested stays a rejection" \
"### Verdict

**Changes requested**

No action has been taken since the last round." \
"false" "changes-requested"

# Same shape for the removed "does not need (code) review" keyword: it has
# no anchor to fall back on (it was removed outright, not anchored), so
# this only ever passed because the fix stops scanning that phrase at all,
# leaving the earlier "Changes requested" line as the only match.
run_test "'does not need review' after Changes requested stays a rejection" \
"### Verdict

**Changes requested**

This does not need review from a human once that's fixed." \
"false" "changes-requested"

# --- gha#845 second review, finding 1: "no action" anchor was too loose ---
#
# The anchor only checked that the verdict line STARTED with "no action",
# which is necessary but not sufficient: this sentence also starts with
# those two words while describing unresolved work, and used to score
# clean=true. The fix requires the rest of that line to carry no
# still-open vocabulary and no rejection keyword before the anchor is
# allowed to classify; here it fires on neither "but" nor "still open", so
# the anchor backs off and nothing else in the line matches either.
run_test "'No action ... but still open issues' is not the clean exemption" \
"### Verdict

No action was taken on the flaky test, but there are still open issues to resolve here." \
"false" "unrecognized"

# The anchor still recognizes the template's actual shape, including the
# now-permitted "needed" suffix, once the guard clauses find nothing open.
run_test "'No action needed -- trivial rename.' is the clean exemption" \
"### Verdict

No action needed -- trivial rename." \
"true" "ready-for-merge"

# --- gha#845 second review, finding 2: heading and verdict on one line ---
#
# header_regex matches "Verdict" wherever it appears on the line, so a
# heading and its verdict content written on the SAME line used to survive
# into content_lines[0] with the "Verdict:" label still attached at the
# front -- which defeated the line-anchored no_action_anchor check and
# scored unrecognized. Stripping the leading heading/label prefix from
# verdict_lines[0] fixes both the ATX-heading-with-colon form and the
# bold-label form.
run_test "ATX heading and verdict on one line ('### Verdict: No action -- trivial')" \
"### Verdict: No action -- trivial" \
"true" "ready-for-merge"

run_test "Bold-label heading and verdict on one line ('**Verdict:** No action ...')" \
"## Code Review

**Verdict:** No action -- automated, trivial PR that does not need code review." \
"true" "ready-for-merge"

run_test "ATX heading and a rejection on one line ('### Verdict: Needs more work')" \
"### Verdict: Needs more work" \
"false" "needs-more-work"

# --- gha#845 second review, finding 3: tab/4-space-indented fences ---
#
# _FENCE_OPEN_RE/_FENCE_CLOSE_RE used to allow only 0-3 spaces of
# indentation before a fence marker, so a tab- or 4-space-indented ```
# fence was not tracked as a fence at all -- the review-data payload it
# enclosed was then scanned like ordinary unfenced text and trusted as the
# live verdict even though the prose verdict said "Needs more work". Both
# regexes now recognize a fence preceded by a tab or by any number of
# spaces.
run_test "A tab-indented fence around a stale CLEAN payload does not override Needs more work" \
"### Verdict

**Needs more work** -- one issue remains.

	\`\`\`
<!-- review-data: {\"schema_version\":\"1.1\",\"verdict\":\"CLEAN\"} -->
	\`\`\`" \
"false" "needs-more-work"

# A payload indented 4 spaces with NO fence markers at all is CommonMark's
# plain indented code block -- a construct the old fence tracking never
# modeled either way, since there is no ``` to look for. It is excluded
# from the payload scan directly (_INDENTED_RE), rather than through fence
# tracking.
run_test "A 4-space-indented stale CLEAN payload (no fence) does not override Needs more work" \
"### Verdict

**Needs more work** -- one issue remains.

    <!-- review-data: {\"schema_version\":\"1.1\",\"verdict\":\"CLEAN\"} -->" \
"false" "needs-more-work"

# --- gha#845 second review, finding 4: an emphasis-only first line ---
#
# content_lines[0] used to be the line the anchor check ran against,
# unconditionally. An emphasis-only line ("**" with nothing else) strips to
# empty text, so when the real verdict sentence sits on a LATER content
# line, the anchor never saw it and the review scored unrecognized. The
# check now runs on the first content line that is non-empty after
# strip_emphasis, which is content_lines[1] here.
run_test "An emphasis-only first content line does not hide the real verdict" \
"### Verdict

**

No action needed -- automated, trivial PR." \
"true" "ready-for-merge"

# --- gha#857 review, finding 1: a payload does not outlive a later verdict ---
#
# gha#850 made the posted review text able to carry an appended self-correction
# alongside the review it corrects. The payload scan is last-MARKER-wins, so
# without the supersession check the retracted review's CLEAN payload decided
# the verdict and require-clean-verdict went green over an explicit retraction.
# The payload here carries the keys classify-review-verdict.sh actually reads,
# because a payload the consumer would ignore cannot pin this. It is not
# production's full shape: run-claude-review-attempt emits it pretty-printed
# inside a <details> block beside a paired json fence, and schema 1.1 also
# requires detailed_assessment and holistic_assessment.
run_test "A retracting correction beats the retracted review's CLEAN payload" \
"### Verdict

**Ready for merge.**

<details>
<summary>Structured Review Data (JSON)</summary>

<!-- review-data: {\"schema_version\":\"1.1\",\"reviewer\":\"claude\",\"commit_sha\":\"abc\",\"verdict\":\"CLEAN\",\"findings\":[]} -->

</details>

On re-reading, my previous verdict was wrong: the change drops a load-bearing guard.

### Verdict

**Needs more work.**" \
"false" "needs-more-work"

# The converse, so the check is not just \"a second heading means not clean\":
# a correction that REVERSES a NOT_CLEAN payload classifies clean, from the
# prose scan rather than from the payload. (An earlier revision called this a
# confirming correction, which is what its heading-form sibling below is; this
# one reverses.)
run_test "A correction reversing a NOT_CLEAN payload classifies clean" \
"### Verdict

**Needs more work.**

<!-- review-data: {\"schema_version\":\"1.1\",\"reviewer\":\"claude\",\"commit_sha\":\"abc\",\"verdict\":\"NOT_CLEAN\",\"findings\":[{\"file\":\"a.sh\",\"line\":1,\"category\":\"bug\",\"message\":\"x\"}]} -->

On re-reading, the guard I flagged is supplied by the caller.

### Verdict

**Ready for merge.**" \
"true" "ready-for-merge"

# gha#863: a label-form tail that confirms the payload does not supersede it.
# Confirming tails remain on the payload fast path.
run_test "A label-form tail after a payload does not supersede it" \
"### Verdict

**Ready for merge.**

<!-- review-data: {\"schema_version\":\"1.1\",\"reviewer\":\"claude\",\"commit_sha\":\"abc\",\"verdict\":\"CLEAN\",\"findings\":[]} -->

Verdict: unchanged after a second read." \
"true" "ready-for-merge"

# gha#863: a label-form tail that genuinely contradicts an earlier CLEAN
# payload stands the fast path down so the prose scan decides.
run_test "A contradicting label-form tail supersedes an earlier CLEAN payload" \
"### Verdict

**Ready for merge.**

<!-- review-data: {\"schema_version\":\"1.1\",\"reviewer\":\"claude\",\"commit_sha\":\"abc\",\"verdict\":\"CLEAN\",\"findings\":[]} -->

Verdict: needs more work after a second read." \
"false" "needs-more-work"

# gha#863: bold label-form contradiction (**Verdict:**)
run_test "A bold contradicting label-form tail supersedes an earlier CLEAN payload" \
"### Verdict

**Ready for merge.**

<!-- review-data: {\"schema_version\":\"1.1\",\"reviewer\":\"claude\",\"commit_sha\":\"abc\",\"verdict\":\"CLEAN\",\"findings\":[]} -->

**Verdict:** Needs more work." \
"false" "needs-more-work"

# gha#863: a contradicting label-form tail supersedes an earlier NOT_CLEAN payload
run_test "A contradicting label-form tail supersedes an earlier NOT_CLEAN payload" \
"### Verdict

**Needs more work.**

<!-- review-data: {\"schema_version\":\"1.1\",\"reviewer\":\"claude\",\"commit_sha\":\"abc\",\"verdict\":\"NOT_CLEAN\",\"findings\":[{\"file\":\"a.sh\",\"line\":1,\"category\":\"bug\",\"message\":\"x\"}]} -->

Verdict: Ready for merge." \
"true" "ready-for-merge"

# gha#863: an agreeing label-form tail keeps the payload fast path
run_test "An agreeing label-form tail keeps the payload fast path" \
"### Verdict

**Ready for merge.**

<!-- review-data: {\"schema_version\":\"1.1\",\"reviewer\":\"claude\",\"commit_sha\":\"abc\",\"verdict\":\"CLEAN\",\"findings\":[]} -->

Verdict: Ready for merge." \
"true" "ready-for-merge"

# gha#863 review finding: a contradicting tail containing an incidental
# confirming word ("stands", "remains") still supersedes the payload.
run_test "A contradicting tail containing incidental confirming words supersedes the payload" \
"### Verdict

**Ready for merge.**

<!-- review-data: {\"schema_version\":\"1.1\",\"reviewer\":\"claude\",\"commit_sha\":\"abc\",\"verdict\":\"CLEAN\",\"findings\":[]} -->

Verdict: Changes requested -- my note about the flaky test stands for the record." \
"false" "changes-requested"

# gha#863 review finding (reverse direction): an approving tail containing
# an incidental confirming word ("remains") still supersedes a NOT_CLEAN payload.
run_test "An approving tail containing incidental confirming words supersedes a NOT_CLEAN payload" \
"### Verdict

**Needs more work.**

<!-- review-data: {\"schema_version\":\"1.1\",\"reviewer\":\"claude\",\"commit_sha\":\"abc\",\"verdict\":\"NOT_CLEAN\",\"findings\":[{\"file\":\"a.sh\",\"line\":1,\"category\":\"bug\",\"message\":\"x\"}]} -->

Verdict: Ready for merge -- the fix remains solid after a second look." \
"true" "ready-for-merge"

# A heading that is merely QUOTED cannot fake a retraction -- the search runs
# over _payload_candidate_text, whose fenced, blockquoted and indented lines
# are already blanked. A review of this very change quotes the heading.
#
# The prose and the payload must DISAGREE here, or the case is vacuous: the
# prose scan strips fences too, so with agreeing prose a wrongly-superseded
# payload falls through to a prose scan that returns the same answer and the
# assertion passes under the very mutation it exists to catch. So the prose
# says ready and the payload says NOT_CLEAN, and only the payload's survival
# produces clean=false.
run_test "A fenced verdict heading after a payload does not supersede it" \
"### Verdict

**Ready for merge.**

<!-- review-data: {\"schema_version\":\"1.1\",\"reviewer\":\"claude\",\"commit_sha\":\"abc\",\"verdict\":\"NOT_CLEAN\",\"findings\":[{\"file\":\"a.sh\",\"line\":1,\"category\":\"bug\",\"message\":\"x\"}]} -->

The span rule keys on a block carrying its own heading, like this one:

\`\`\`markdown
### Verdict

**Needs more work.**
\`\`\`" \
"false" "needs-more-work"

# The blockquote arm of the same exclusion, on the same disagreeing pair.
# It is guarded twice, so no SINGLE mutation reddens it: blanking the line
# leaves a heading regex that admits no `>`, and admitting `>` leaves a line
# that was already blanked. Mutating both together is what kills it -- read
# the survivor as the other gate holding, not as missing coverage.
run_test "A blockquoted verdict heading after a payload does not supersede it" \
"### Verdict

**Ready for merge.**

<!-- review-data: {\"schema_version\":\"1.1\",\"reviewer\":\"claude\",\"commit_sha\":\"abc\",\"verdict\":\"NOT_CLEAN\",\"findings\":[{\"file\":\"a.sh\",\"line\":1,\"category\":\"bug\",\"message\":\"x\"}]} -->

Quoting the shape the span rule keys on:

> ### Verdict
>
> **Needs more work.**" \
"false" "needs-more-work"

# gha#857 review round 2, finding 1: the supersession signal is a verdict
# heading PROPER, not any heading whose text begins with the word. A single
# uncorrected review that writes an ordinary section after its payload must
# keep the fast path -- a prefix match discarded it and re-scored the review
# from prose, which is the gha#811 failure the fast path exists to prevent.
# The prose here names a deadlock, so the payload surviving is the only way
# to reach ready-for-merge.
run_test "A 'Verdict rationale' section after a payload does not supersede it" \
"### Verdict

**Ready for merge.**

<!-- review-data: {\"schema_version\":\"1.1\",\"reviewer\":\"claude\",\"commit_sha\":\"abc\",\"verdict\":\"CLEAN\",\"findings\":[]} -->

### Verdict rationale

The subject of this PR is a concurrency deadlock, which is blocked upstream." \
"true" "ready-for-merge"

run_test "A 'Verdict summary' section after a payload does not supersede it" \
"### Verdict

**Ready for merge.**

<!-- review-data: {\"schema_version\":\"1.1\",\"reviewer\":\"claude\",\"commit_sha\":\"abc\",\"verdict\":\"CLEAN\",\"findings\":[]} -->

### Verdict summary

The subject of this PR is a concurrency deadlock, which is blocked upstream." \
"true" "ready-for-merge"

# gha#857 review round 3, finding 1: a status written on the heading line is a
# form this file handles deliberately in its own prose scan, so it must
# supersede too. Requiring the word to end the line let this spelling through,
# leaving the retracted review's CLEAN payload deciding -- the very failure the
# rule exists to stop.
run_test "A one-line 'Verdict: <status>' correction supersedes the payload" \
"### Verdict

**Ready for merge.**

<!-- review-data: {\"schema_version\":\"1.1\",\"reviewer\":\"claude\",\"commit_sha\":\"abc\",\"verdict\":\"CLEAN\",\"findings\":[]} -->

On re-reading, my previous verdict was wrong: the change drops a guard.

### Verdict: Needs more work" \
"false" "needs-more-work"

# gha#857 review round 3, finding 2: an emphasised heading is NOT a supersession
# signal, because check-review-execution.sh's authored_heading rejects it too --
# so the span rule reads such a block as a gha#710 tail, whose meaning is
# confirmation, and reading it as a retraction here would invert it. Production
# mandates `### Verdict` with one marker and not two, so nothing following the
# template writes this. The prose names a deadlock, so only the payload
# surviving reaches ready-for-merge.
run_test "An emphasised verdict heading after a payload does not supersede it" \
"### Verdict

**Ready for merge.**

<!-- review-data: {\"schema_version\":\"1.1\",\"reviewer\":\"claude\",\"commit_sha\":\"abc\",\"verdict\":\"CLEAN\",\"findings\":[]} -->

### **Verdict:**

Unchanged after a second read of the deadlock this PR is blocked on." \
"true" "ready-for-merge"

# gha#857 review round 3, finding 5: two spaces then a tab is column 4, which is
# indented code to CommonMark and to the jq sibling, but _INDENTED_RE does not
# blank it and a `^[ \t]*` anchor admitted it. The anchor is `^ {0,3}` now.
run_test "A tab-indented verdict heading after a payload does not supersede it" \
"### Verdict

**Ready for merge.**

<!-- review-data: {\"schema_version\":\"1.1\",\"reviewer\":\"claude\",\"commit_sha\":\"abc\",\"verdict\":\"CLEAN\",\"findings\":[]} -->

  	### Verdict

Unchanged after a second read of the deadlock this PR is blocked on." \
"true" "ready-for-merge"

# gha#857 review round 4, finding 1: the separator alternatives must require
# whitespace before a dash, or they match a hyphenated WORD rather than a
# separator. "verdict-bearing" is vocabulary this repo writes constantly, so a
# review OF this repo heading a section that way had the reviewed PR's payload
# discarded and the review re-scored from prose -- the same gha#811 failure the
# round-2 tightening closed for two other spellings, re-opened by the round-3
# widening. The self-implicating example, again.
run_test "A hyphenated word after 'Verdict' in a heading does not supersede" \
"### Verdict

**Ready for merge.**

<!-- review-data: {\"schema_version\":\"1.1\",\"reviewer\":\"claude\",\"commit_sha\":\"abc\",\"verdict\":\"CLEAN\",\"findings\":[]} -->

### Verdict-bearing span rule

The subject of this PR is a concurrency deadlock, which is blocked upstream." \
"true" "ready-for-merge"

# A dash with whitespace around it IS a separator, so the fix cannot be read as
# "no dash ever counts".
run_test "A spaced dash after 'Verdict' in a heading does supersede" \
"### Verdict

**Ready for merge.**

<!-- review-data: {\"schema_version\":\"1.1\",\"reviewer\":\"claude\",\"commit_sha\":\"abc\",\"verdict\":\"CLEAN\",\"findings\":[]} -->

On re-reading, my previous verdict was wrong: the change drops a guard.

### Verdict - needs more work" \
"false" "needs-more-work"

# gha#857 review round 5, finding 1: standing the fast path down must not
# manufacture a red check. A CONFIRMING tail in heading form states no polarity
# the prose scan recognises, so discarding the payload outright returned
# `unrecognized` and reddened a review nobody retracted -- the same direction the
# emphasis rule was tightened to avoid, reached through the accepted spelling.
# The payload is held as a floor instead. The suite pinned only the LABEL
# spelling of this sentence before, which is the one shape the rule deliberately
# ignores, so the accepted shape went untested.
run_test "A confirming heading-form tail falls back to the payload, not unrecognized" \
"### Verdict

**Ready for merge.**

<!-- review-data: {\"schema_version\":\"1.1\",\"reviewer\":\"claude\",\"commit_sha\":\"abc\",\"verdict\":\"CLEAN\",\"findings\":[]} -->

### Verdict

Unchanged after a second read." \
"true" "ready-for-merge"

# The same floor under a NOT_CLEAN payload, so the fallback is not "assume
# clean": a held payload decides in whichever direction it was written.
run_test "A confirming heading-form tail falls back to a NOT_CLEAN payload too" \
"### Verdict

**Needs more work.**

<!-- review-data: {\"schema_version\":\"1.1\",\"reviewer\":\"claude\",\"commit_sha\":\"abc\",\"verdict\":\"NOT_CLEAN\",\"findings\":[{\"file\":\"a.sh\",\"line\":1,\"category\":\"bug\",\"message\":\"x\"}]} -->

### Verdict

Unchanged after a second read." \
"false" "needs-more-work"

# gha#857 review round 5, finding 2: a qualified retraction heading must still
# supersede. Enumerating separators excluded these, leaving the stale CLEAN
# payload deciding -- the failure the rule exists to stop.
run_test "A parenthesised qualifier after 'Verdict' still supersedes" \
"### Verdict

**Ready for merge.**

<!-- review-data: {\"schema_version\":\"1.1\",\"reviewer\":\"claude\",\"commit_sha\":\"abc\",\"verdict\":\"CLEAN\",\"findings\":[]} -->

On re-reading, my previous verdict was wrong: the change drops a guard.

### Verdict (revised)

**Needs more work.**" \
"false" "needs-more-work"

run_test "A comma-qualified verdict heading still supersedes" \
"### Verdict

**Ready for merge.**

<!-- review-data: {\"schema_version\":\"1.1\",\"reviewer\":\"claude\",\"commit_sha\":\"abc\",\"verdict\":\"CLEAN\",\"findings\":[]} -->

On re-reading, my previous verdict was wrong: the change drops a guard.

### Verdict, revised

**Needs more work.**" \
"false" "needs-more-work"

# gha#857 review round 6, findings 1 and 2: the held payload must pass the same
# trust test the primary fast path applies. It is captured before any isinstance
# check, so a non-dict payload reached .get and killed the run with a traceback,
# and a dict lacking schema_version -- which the primary path refuses -- was
# trusted here, turning a payload neither contract accepts into an asserted
# clean verdict. Both must fall through to the ordinary scan.
run_test "A scalar payload under a confirming tail does not crash the run" "### Verdict

**Ready for merge.**

<!-- review-data: 42 -->

### Verdict

Unchanged after a second read." "false" "unrecognized"

run_test "A schema-less payload is not trusted as the fallback floor" "### Verdict

**Ready for merge.**

<!-- review-data: {\"verdict\": \"CLEAN\"} -->

### Verdict

Unchanged after a second read." "false" "unrecognized"

# gha#857 review round 6, finding 4: a hyphen JOINED to the next word is a
# continuation whether or not a space precedes it. Keying on the preceding space
# read this as a separator and discarded the payload.
run_test "A spaced hyphen joined to the next word does not supersede" "### Verdict

**Ready for merge.**

<!-- review-data: {\"schema_version\":\"1.1\",\"reviewer\":\"claude\",\"commit_sha\":\"abc\",\"verdict\":\"CLEAN\",\"findings\":[]} -->

### Verdict -bearing span rule

The subject of this PR is a concurrency deadlock, which is blocked upstream." "true" "ready-for-merge"

# gha#857 review round 6, finding 3: the prose claims both dash spellings are
# admitted and only the spaced one was pinned.
#
# The em dash is built from explicit UTF-8 BYTES ($'\xe2\x80\x94'), so this file
# stays ASCII per this repo's no-non-ASCII-punctuation-in-source rule while a real
# U+2014 reaches the script. Two earlier drafts were vacuous: one wrote the escape
# inside an ordinary double-quoted string, where bash leaves it literal, and the
# next used $'\u2014', which THIS bash also leaves literal -- measured, GNU bash
# 5.1.16 msys prints the six characters rather than the dash. Both passed on the
# BACKSLASH not being a word character, testing nothing about em dashes. The byte
# form is portable across bash builds; verify with od -c before trusting a case
# that turns on a non-ASCII character.
run_test "An unspaced em dash after 'Verdict' still supersedes" "### Verdict

**Ready for merge.**

<!-- review-data: {\"schema_version\":\"1.1\",\"reviewer\":\"claude\",\"commit_sha\":\"abc\",\"verdict\":\"CLEAN\",\"findings\":[]} -->

On re-reading, my previous verdict was wrong: the change drops a guard.

### Verdict"$'\xe2\x80\x94'"revised

**Needs more work.**" \
"false" "needs-more-work"

# gha#862: an unterminated `<!--` inside an inline code span in a trailing block
# does not blank following lines. Pre-#862, strip_machine_payloads stripped
# comments before code spans, so `<!--` inside `...` blanked the rest of the
# body and hid the superseding rejection.
run_test "An unterminated HTML comment marker inside an inline code span does not blank following lines" "### Verdict

**Ready for merge.**

<!-- review-data: {\"schema_version\":\"1.1\",\"reviewer\":\"claude\",\"commit_sha\":\"abc\",\"verdict\":\"CLEAN\",\"findings\":[]} -->

In an earlier attempt I considered using \`<!-- review-data:\` but discarded it.

### Verdict

**Needs more work.**" \
"false" "needs-more-work"

# gha#862 counterweight: an unclosed backtick across paragraphs does not
# swallow a subsequent machine payload because strip_code_spans resets at blank lines.
run_test "An unclosed backtick across paragraphs does not swallow a subsequent machine payload" "Note on the \`setting flag.

<!-- review-data: {\"schema_version\":\"1.1\",\"reviewer\":\"claude\",\"commit_sha\":\"abc\",\"verdict\":\"CLEAN\",\"findings\":[]} -->

### Verdict

**Ready for merge.**" \
"true" "ready-for-merge"

# gha#862 counterweight (same block): an unclosed backtick in the same paragraph
# block pairs with a later backtick across a payload marker. Stripping code spans
# first blanks the text between the backticks, swallowing the heading if the closer
# is on the heading line. With no other surviving verdict heading elsewhere in the body,
# the classifier safely falls back to no-verdict (fail-closed) rather than false-CLEAN.
run_test "An unclosed backtick in the same paragraph block as a payload marker swallows to the closing backtick" "See the \`docs for details.
<!-- review-data: {\"schema_version\":\"1.1\",\"reviewer\":\"claude\",\"commit_sha\":\"abc\",\"verdict\":\"NOT_CLEAN\",\"findings\":[{\"file\":\"a\"}]} -->
### Verdict\` is what follows.
**Needs more work.**" \
"false" "no-verdict"

# gha#862 / review round 3 finding: in a multi-heading body within the same
# paragraph block, an unclosed backtick that swallows a later retraction's
# heading and polarity keyword leaves an earlier surviving verdict heading
# as the last match (pre-existing in strip_code_spans).
run_test "An unclosed backtick swallowing a later rejection in the same block reverts to an earlier verdict" "### Verdict
**Ready for merge.**
Actually wait, \`reconsider:
### Verdict
**Needs more work due to \`real issues found.**" \
"true" "ready-for-merge"

# gha#849: a disclaimer clarifying scope (e.g. "it is not a claim that the PR is fully clean")
# does not flip an affirmative Ready for merge verdict to needs-more-work.
run_test "Ready for merge with fully-clean disclaimer (ai-config#3361 exact reproduction)" "### Verdict

**Ready for merge** (content verdict on the diff itself). Per this run's verdict-semantics instructions, this reflects that the diff has no content defects and no check has failed "$'\xe2\x80\x94'" it is not a claim that the PR is fully clean end-to-end. I confirmed via \`python3 scripts/check-pr-fully-clean.py 3361 -R Morrison-Lab/ai-config\` (exit 1) that \`validate\` and \`review / claude-review\` checks are still \`in_progress\` and no automated review has posted yet; those are in-flight/merge-gate matters for the workflow to resolve, not content findings against the diff. One non-blocking structural suggestion noted above.

**Stopping Point**: Clean stopping point reached.

Reviewed commit: 3dc2ad758374b641822aee4fc44841b6f6ec222b" \
"true" "ready-for-merge"

run_test "Ready for merge followed by a guarantee disclaimer" "### Verdict

**Ready for merge**. Note: this is not a guarantee that the PR is fully clean." \
"true" "ready-for-merge"

run_test "Ready for merge followed by an assertion disclaimer" "### Verdict

**Ready for merge**. Note: this is not claiming that the PR is approved by CI." \
"true" "ready-for-merge"

run_test "Ready for merge followed by without-claiming disclaimer" "### Verdict

**Ready for merge**. Without claiming that the branch is fully clean." \
"true" "ready-for-merge"

run_test "Ready for merge followed by not-to-say disclaimer" "### Verdict

**Ready for merge**. This is not to say that the whole test suite is clean." \
"true" "ready-for-merge"

run_test "Ready for merge followed by meant-as-a-claim disclaimer" "### Verdict

**Ready for merge**. Not meant as a claim that all checks are clean." \
"true" "ready-for-merge"

run_test "A subsequent un-disclaimed rejection still overrides Ready for merge" "### Verdict

**Ready for merge**.

Wait, actually this is not clean." \
"false" "needs-more-work"

run_test "A standalone disclaimer without an affirmative verdict is unrecognized" "### Verdict

This is not a claim that the PR is fully clean." \
"false" "unrecognized"

run_test "A rejection followed by a disclaimer remains a rejection" "### Verdict

Needs more work. This is not a claim that the PR is fully clean." \
"false" "needs-more-work"

run_test "Triage exemption followed by a disclaimer remains ready-for-merge" "### Verdict

**No action -- automated, trivial PR that does not need code review**. Note: this is not a claim that the PR is fully clean." \
"true" "ready-for-merge"

run_test "Ready for merge followed by 'does not mean that' disclaimer" "### Verdict

**Ready for merge**. This does not mean that the PR is fully clean." \
"true" "ready-for-merge"

run_test "Ready for merge followed by 'does not imply that' disclaimer" "### Verdict

**Ready for merge**. This does not imply that the PR is fully clean." \
"true" "ready-for-merge"

run_test "Ready for merge followed by 'does not indicate that' disclaimer" "### Verdict

**Ready for merge**. This does not indicate that the PR is fully clean." \
"true" "ready-for-merge"

run_test "An unpunctuated rejection following a disclaimer remains a rejection" "### Verdict

It is not a claim that the PR is clean because it needs work." \
"false" "needs-more-work"

run_test "Ready for merge with disclaimer in an aside" "### Verdict

**Ready for merge**. Note: not -- per the claim that CI is running -- clean." \
"true" "ready-for-merge"

run_test "Standalone adverb-interrupted disclaimers are unrecognized" "### Verdict

This is not merely a claim that the PR is clean." \
"false" "unrecognized"

run_test "Standalone technically-interrupted disclaimer is unrecognized" "### Verdict

This is not technically a claim that the PR is clean." \
"false" "unrecognized"

run_test "Standalone no-guarantee disclaimer is unrecognized" "### Verdict

There is no guarantee that the PR is fully clean." \
"false" "unrecognized"

run_test "Ready for merge followed by no-guarantee disclaimer" "### Verdict

**Ready for merge**. There is no guarantee that the PR is fully clean." \
"true" "ready-for-merge"

run_test "Standalone comma-delimited disclaimer aside is unrecognized" "### Verdict

This is not, per the claim that CI is still running, clean overall." \
"false" "unrecognized"

run_test "Rejection followed by comma-delimited disclaimer aside remains a rejection" "### Verdict

Needs more work.

This is not, per the claim that CI is still running, clean overall." \
"false" "needs-more-work"

run_test "Standalone semicolon-delimited disclaimer aside is unrecognized" "### Verdict

This is not; per the claim that CI is still running; clean overall." \
"false" "unrecognized"

run_test "Ready for merge followed by comma-delimited disclaimer aside" "### Verdict

**Ready for merge**.

This is not, per the claim that CI is still running, clean overall." \
"true" "ready-for-merge"

run_test "Standalone 'no findings' disclaimer is unrecognized" "### Verdict

This is not a claim that there are no findings." \
"false" "unrecognized"

run_test "Rejection followed by 'no findings' disclaimer remains a rejection" "### Verdict

Needs more work.

This is not a claim that there are no findings." \
"false" "needs-more-work"

run_test "Standalone 'no blockers' disclaimer is unrecognized" "### Verdict

This is not a claim that there are no blockers." \
"false" "unrecognized"

run_test "Rejection followed by 'no blockers' disclaimer remains a rejection" "### Verdict

Needs more work.

This is not a claim that there are no blockers." \
"false" "needs-more-work"

run_test "Ready for merge followed by 'no blockers' disclaimer" "### Verdict

**Ready for merge**.

This is not a claim that there are no blockers." \
"true" "ready-for-merge"

# --- gha#932: Review on closed/merged PR must not produce a clean verdict ---

run_test "Prose verdict 'No action — PR is closed/merged' classifies as skipped" "### Verdict

**No action — PR is closed/merged**" \
"false" "skipped"

run_test "ATX on-line verdict '### Verdict: No action -- PR is closed' classifies as skipped" \
"### Verdict: No action -- PR is closed" \
"false" "skipped"

run_test "ATX on-line verdict '### Verdict: Skipped -- PR is merged' classifies as skipped" \
"### Verdict: Skipped -- PR is merged" \
"false" "skipped"

run_test "ATX on-line verdict '### Verdict: PR is closed/merged' classifies as skipped" \
"### Verdict: PR is closed/merged" \
"false" "skipped"

run_test "Structured payload with SKIPPED verdict classifies as skipped" "### Verdict

**No action — PR is closed/merged**

<!-- review-data:
{
  \"schema_version\": \"1.1\",
  \"reviewer\": \"claude\",
  \"commit_sha\": \"unknown\",
  \"verdict\": \"SKIPPED\",
  \"findings\": [],
  \"detailed_assessment\": \"No paths were inspected because the PR state is closed and merged.\",
  \"holistic_assessment\": \"Review skipped without inspection because the pull request is closed or merged.\"
}
-->" \
"false" "skipped"

run_test "Payload with CLEAN but unknown commit_sha and closed/merged prose classifies as skipped (gha#932)" "### Verdict

**No action — PR is closed/merged**

<!-- review-data:
{
  \"schema_version\": \"1.1\",
  \"reviewer\": \"claude\",
  \"commit_sha\": \"unknown\",
  \"verdict\": \"CLEAN\",
  \"findings\": [],
  \"detailed_assessment\": \"No paths were inspected because the PR state is closed and merged.\",
  \"holistic_assessment\": \"No whole-change concerns after checking requirements, integration, regression risk, scope, and validation.\"
}
-->" \
"false" "skipped"

run_test "Payload with CLEAN but null commit_sha and closed/merged prose classifies as skipped" "### Verdict

**No action — PR is closed/merged**

<!-- review-data:
{
  \"schema_version\": \"1.1\",
  \"reviewer\": \"claude\",
  \"commit_sha\": null,
  \"verdict\": \"CLEAN\",
  \"findings\": []
}
-->" \
"false" "skipped"

run_test "Payload with CLEAN but placeholder <sha> commit_sha and closed/merged prose classifies as skipped" "### Verdict

**No action — PR is closed/merged**

<!-- review-data:
{
  \"schema_version\": \"1.1\",
  \"reviewer\": \"claude\",
  \"commit_sha\": \"<sha>\",
  \"verdict\": \"CLEAN\",
  \"findings\": []
}
-->" \
"false" "skipped"

run_test "No action needed prose mentioning past merge in previous commit classifies as ready-for-merge (gha#932)" "### Verdict

**No action needed** — the fix was already merged in a previous commit." \
"true" "ready-for-merge"

run_test "No action PR closed classifies as skipped (gha#932)" "### Verdict

No action: PR is closed" \
"false" "skipped"

run_test "No action PR merged classifies as skipped (gha#932)" "### Verdict

No action - PR is merged" \
"false" "skipped"

run_test "Review skipped classifies as skipped (gha#932)" "### Verdict

Review skipped: PR is closed" \
"false" "skipped"

run_test "Verdict opening with Merged fixes without clean kw classifies as unrecognized not skipped (gha#932)" "### Verdict

Merged in the latest fixes and the diff looks good overall." \
"false" "unrecognized"

run_test "Verdict opening with Closed nit without clean kw classifies as unrecognized not skipped (gha#932)" "### Verdict

Closed out the remaining nit; looks good." \
"false" "unrecognized"

run_test "Verdict opening with Closed-form derivation without clean kw classifies as unrecognized not skipped (gha#932)" "### Verdict

Closed-form derivation checks out; no issues found." \
"false" "unrecognized"

run_test "Verdict opening with Closed-form derivation and approved classifies as approved (gha#932)" "### Verdict

**Approved** — closed-form derivation checks out; no issues found." \
"true" "approved"

run_test "Verdict opening with Merged fixes and ready for merge classifies as ready-for-merge (gha#932)" "### Verdict

**Ready for merge** — merged in the latest fixes." \
"true" "ready-for-merge"

# --- gha#965: unreviewed commits skip guard ---

run_test "Unreviewed commits with prose 'no new diff' fails closed to unreviewed-commits-skipped (gha#965)" "### Verdict

**Ready for merge**

All changes in this PR were reviewed in the previous round. No new commits or modifications have been made since the last review." \
"false" "unreviewed-commits-skipped" "5"

# gha#1010: the review prompt's confirming-review guidance offers "no code
# changed since the last review" as a reason, so that wording must trip the
# guard too; after a force-push the count is 1 and it would otherwise pass.
run_test "Unreviewed commits with prose 'no code changed' fails closed (gha#1010)" "### Verdict

**Ready for merge**

No code changed since the last review; the prior verdict still stands." \
"false" "unreviewed-commits-skipped" "1"

run_test "Unreviewed commits (0) with 'no code changed' remains clean (gha#1010)" "### Verdict

**Ready for merge**

No code changed since the last review; the prior verdict still stands." \
"true" "ready-for-merge" "0"

# gha#2871: a review of a comment-only commit says "no code changed" about the
# commit it read. That one pattern is set aside only when the review-data
# payload sets new_commits to NON_CODE and lists in new_commits_read exactly
# the unreviewed commits the workflow computed (UNREVIEWED_SHAS, the 7th
# run_test argument). commit_sha is filled in by the prompt's template, so it
# is no evidence; wording alone never excuses the pattern, and reviews that
# saw no diff still fail.
# Each failing case below breaks exactly one condition and keeps the rest true.
LDS4310_HEAD="401fa2cdcb3094e97eff3f6e6c2d9cc2dac0f5db"
OTHER_SHA="0123456789abcdef0123456789abcdef01234567"
THIRD_SHA="89abcdef0123456789abcdef0123456789abcdef"
nc_payload() {
  # $1: the extra fields after "findings": [], with their leading comma.
  printf '<!-- review-data: {"schema_version": "1.1", "commit_sha": "%s", "verdict": "CLEAN", "findings": []%s} -->' "$LDS4310_HEAD" "$1"
}
nc_read() {
  # $1: the new_commits_read JSON array.
  nc_payload ", \"new_commits\": \"NON_CODE\", \"new_commits_read\": $1"
}
NON_CODE_PAYLOAD="$(nc_read "[\"$LDS4310_HEAD\"]")"
LDS4310_PAYLOAD="<!-- review-data: {\"schema_version\": \"1.0\", \"commit_sha\": \"$LDS4310_HEAD\", \"verdict\": \"CLEAN\", \"findings\": []} -->"
LDS4310_TEXT="### Prior findings

None. The prior CLEAN verdict still stands, because this commit changes only a comment and the comment is accurate.

### Verdict

**No blocking issues.** I did not rerun the tests, because no code changed. I did not check mergeability."
NO_CODE_VERDICT="### Verdict

**No blocking issues.** No code changed."

run_test "'no code changed' with NON_CODE naming the computed commit stays clean (gha#2871, lds#4310)" "$LDS4310_TEXT

$NON_CODE_PAYLOAD" \
"true" "ready-for-merge" "1" "$LDS4310_HEAD" "$LDS4310_HEAD"

run_test "NON_CODE naming both computed commits, abbreviated and in any order, stays clean (gha#2871)" "$NO_CODE_VERDICT

$(nc_read "[\"${LDS4310_HEAD:0:7}\", \"${OTHER_SHA:0:9}\"]")" \
"true" "ready-for-merge" "2" "$LDS4310_HEAD" "$OTHER_SHA $LDS4310_HEAD"

run_test "lds#4310's own review, whose payload sets no new_commits, still fails closed (gha#2871)" "$LDS4310_TEXT

$LDS4310_PAYLOAD" \
"false" "unreviewed-commits-skipped" "1" "$LDS4310_HEAD" "$LDS4310_HEAD"

run_test "new_commits CODE does not excuse 'no code changed' (gha#2871)" "$NO_CODE_VERDICT

$(nc_payload ", \"new_commits\": \"CODE\", \"new_commits_read\": [\"$LDS4310_HEAD\"]")" \
"false" "unreviewed-commits-skipped" "1" "$LDS4310_HEAD" "$LDS4310_HEAD"

run_test "NON_CODE with no new_commits_read still fails closed (gha#2871)" "$NO_CODE_VERDICT

$(nc_payload ", \"new_commits\": \"NON_CODE\"")" \
"false" "unreviewed-commits-skipped" "1" "$LDS4310_HEAD" "$LDS4310_HEAD"

run_test "NON_CODE when the workflow computed no exact range (sentinel count 1) fails closed (gha#2871, gha#1010)" "### Verdict

**No blocking issues.** No code changed since the last review.

$NON_CODE_PAYLOAD" \
"false" "unreviewed-commits-skipped" "1" "$LDS4310_HEAD" ""

run_test "NON_CODE over zero commits read, with no computed range, fails closed (gha#2871, gha#965)" "$NO_CODE_VERDICT

$(nc_read "[]")" \
"false" "unreviewed-commits-skipped" "1" "$LDS4310_HEAD" ""

run_test "NON_CODE over zero commits read fails closed (gha#2871, gha#965)" "$NO_CODE_VERDICT

$(nc_read "[]")" \
"false" "unreviewed-commits-skipped" "1" "$LDS4310_HEAD" "$LDS4310_HEAD"

run_test "NON_CODE leaving out one computed commit fails closed (gha#2871)" "$NO_CODE_VERDICT

$NON_CODE_PAYLOAD" \
"false" "unreviewed-commits-skipped" "2" "$LDS4310_HEAD" "$OTHER_SHA $LDS4310_HEAD"

run_test "NON_CODE listing a made-up commit in place of a computed one fails closed (gha#2871)" "$NO_CODE_VERDICT

$(nc_read "[\"deadbee\", \"$LDS4310_HEAD\"]")" \
"false" "unreviewed-commits-skipped" "2" "$LDS4310_HEAD" "$OTHER_SHA $LDS4310_HEAD"

run_test "NON_CODE listing an extra commit fails closed (gha#2871)" "$NO_CODE_VERDICT

$(nc_read "[\"$OTHER_SHA\", \"$LDS4310_HEAD\"]")" \
"false" "unreviewed-commits-skipped" "1" "$LDS4310_HEAD" "$LDS4310_HEAD"

run_test "NON_CODE listing one computed commit twice, at two lengths, fails closed (gha#2871)" "$NO_CODE_VERDICT

$(nc_read "[\"$LDS4310_HEAD\", \"${LDS4310_HEAD:0:7}\"]")" \
"false" "unreviewed-commits-skipped" "2" "$LDS4310_HEAD" "$OTHER_SHA $LDS4310_HEAD"

run_test "NON_CODE listing a prefix two computed commits share fails closed (gha#2871)" "$NO_CODE_VERDICT

$(nc_read "[\"0123456\", \"$THIRD_SHA\"]")" \
"false" "unreviewed-commits-skipped" "2" "$LDS4310_HEAD" "${OTHER_SHA} 0123456fffffffffffffffffffffffffffffffff"

run_test "NON_CODE listing an empty sha fails closed (gha#2871)" "$NO_CODE_VERDICT

$(nc_read "[\"\"]")" \
"false" "unreviewed-commits-skipped" "1" "$LDS4310_HEAD" "$LDS4310_HEAD"

run_test "NON_CODE listing a non-string fails closed (gha#2871)" "$NO_CODE_VERDICT

$(nc_read "[7]")" \
"false" "unreviewed-commits-skipped" "1" "$LDS4310_HEAD" "$LDS4310_HEAD"

run_test "NON_CODE with new_commits_read an object of SHA keys fails closed (gha#2871)" "$NO_CODE_VERDICT

$(nc_read "{\"$LDS4310_HEAD\": 1}")" \
"false" "unreviewed-commits-skipped" "1" "$LDS4310_HEAD" "$LDS4310_HEAD"

run_test "NON_CODE with new_commits_read a bare string fails closed (gha#2871)" "$NO_CODE_VERDICT

$(nc_read "\"$LDS4310_HEAD\"")" \
"false" "unreviewed-commits-skipped" "1" "$LDS4310_HEAD" "$LDS4310_HEAD"

run_test "A computed range whose length differs from the count is refused (gha#2871)" "$NO_CODE_VERDICT

$NON_CODE_PAYLOAD" \
"false" "unreviewed-commits-skipped" "2" "$LDS4310_HEAD" "$LDS4310_HEAD"

run_test "A computed range holding an abbreviated sha is refused (gha#2871)" "$NO_CODE_VERDICT

$(nc_read "[\"${LDS4310_HEAD:0:7}\"]")" \
"false" "unreviewed-commits-skipped" "1" "$LDS4310_HEAD" "${LDS4310_HEAD:0:12}"

run_test "A computed range listing one commit twice matches no list one to one (gha#2871)" "$NO_CODE_VERDICT

$(nc_read "[\"$LDS4310_HEAD\", \"${LDS4310_HEAD:0:8}\"]")" \
"false" "unreviewed-commits-skipped" "2" "$LDS4310_HEAD" "$LDS4310_HEAD $LDS4310_HEAD"

run_test "NON_CODE does not excuse 'no new diff' (gha#2871)" "### Verdict

**No blocking issues.** No new diff exists since the last round.

$NON_CODE_PAYLOAD" \
"false" "unreviewed-commits-skipped" "1" "$LDS4310_HEAD" "$LDS4310_HEAD"

run_test "A described comment-only commit without new_commits still fails closed (gha#2871)" "### Verdict

**Ready for merge.** This is not a docs-only change, but no code changed in the range I read.

$LDS4310_PAYLOAD" \
"false" "unreviewed-commits-skipped" "1" "$LDS4310_HEAD" "$LDS4310_HEAD"

run_test "NON_CODE in data with no schema_version still fails closed (gha#2871)" "$NO_CODE_VERDICT

<!-- review-data: {\"commit_sha\": \"$LDS4310_HEAD\", \"verdict\": \"CLEAN\", \"findings\": [], \"new_commits\": \"NON_CODE\", \"new_commits_read\": [\"$LDS4310_HEAD\"]} -->" \
"false" "unreviewed-commits-skipped" "1" "$LDS4310_HEAD" "$LDS4310_HEAD"

run_test "Unreviewed commits with payload CLEAN but text 'no new diff' fails closed (gha#965)" "### Verdict

**Ready for merge**

All content in this PR was already reviewed in round 1; no new diff exists.

<!-- review-data: {\"schema_version\": \"1\", \"verdict\": \"CLEAN\", \"findings\": [], \"commit_sha\": \"1234567890123456789012345678901234567890\"} -->" \
"false" "unreviewed-commits-skipped" "3"

run_test "Unreviewed commits with payload SKIPPED fails closed (gha#965)" "### Verdict

**Skipped**

<!-- review-data: {\"schema_version\": \"1\", \"verdict\": \"SKIPPED\", \"findings\": [], \"commit_sha\": \"1234567890123456789012345678901234567890\"} -->" \
"false" "unreviewed-commits-skipped" "2"

run_test "Unreviewed commits (0) with 'no new diff' remains clean when count is 0 (gha#965)" "### Verdict

**Ready for merge**

No new commits have landed since the prior review." \
"true" "ready-for-merge" "0"

run_test "Unreviewed commits (5) with genuine clean review remains clean (gha#965)" "### Verdict

**Ready for merge**

The 5 commits cleanly implement the feature and all tests pass." \
"true" "ready-for-merge" "5"

run_test "Unreviewed commits (5) with 'no new diff' inside code span remains clean (gha#965)" "### Verdict

**Ready for merge**

The 5 commits implement protection when reviews claim \`no new diff\`." \
"true" "ready-for-merge" "5"

run_test "Unreviewed commits (5) with 'no new diff' inside blockquote remains clean (gha#965)" "> No new commits have landed since the prior review.

### Verdict

**Ready for merge**

The 5 commits address all feedback and pass tests." \
"true" "ready-for-merge" "5"

run_test "Unreviewed commits (5) with 'no new diff' inside fenced code block remains clean (gha#965)" "\`\`\`diff
+ no new diff exists
\`\`\`

### Verdict

**Ready for merge**

The 5 commits cleanly implement the feature." \
"true" "ready-for-merge" "5"

run_test "Unreviewed commits (5) with 'no new content' in ordinary sentence remains clean (gha#965)" "### Verdict

**Ready for merge**

The 5 commits update layout styling; no new content was added to the chapters." \
"true" "ready-for-merge" "5"

run_test "Unreviewed commits (5) with single-quoted 'no new diff' in plain prose remains clean (gha#965)" "## Code Review

The author fixed the bug where a review declares 'no new diff'.

### Verdict

**Ready for merge**

The 5 commits cleanly implement the feature." \
"true" "ready-for-merge" "5"

run_test "Unreviewed commits (5) with double-quoted \"no new diff\" in plain prose remains clean (gha#965)" "## Code Review

The author fixed the bug where a review declares \"no new diff\".

### Verdict

**Ready for merge**

The 5 commits cleanly implement the feature." \
"true" "ready-for-merge" "5"

run_test "Unreviewed commits (5) with curly-quoted “no new diff” in plain prose remains clean (gha#965)" "## Code Review

The author fixed the bug where a review declares “no new diff”.

### Verdict

**Ready for merge**

The 5 commits cleanly implement the feature." \
"true" "ready-for-merge" "5"

run_test "Unreviewed commits (5) with contractions and single-quoted 'no new diff' remains clean (gha#965)" "## Code Review

I don't think it's problematic, but we shouldn't allow 'no new diff'.

### Verdict

**Ready for merge**

The 5 commits cleanly implement the feature." \
"true" "ready-for-merge" "5"

run_test "Unreviewed commits (5) with unquoted plain prose 'a no new diff claim' remains clean (gha#965)" "## Code Review

The author fixed the bug where a review declares a no new diff claim.

### Verdict

**Ready for merge**

The 5 commits cleanly implement the feature." \
"true" "ready-for-merge" "5"

run_test "Unreviewed commits (5) with unquoted plain prose 'fixed the no new diff bug' remains clean (gha#965)" "## Code Review

This change fixed the no new diff bug and handles no new diff checks.

### Verdict

**Ready for merge**

The 5 commits cleanly implement the feature." \
"true" "ready-for-merge" "5"

run_test "Unreviewed commits (5) with structural match (commit_sha == head_sha) remains clean (gha#965)" "## Code Review

Everything looks clean and thoroughly reviewed.

### Verdict

**Ready for merge**

<!-- review-data: {\"schema_version\": \"1\", \"verdict\": \"CLEAN\", \"findings\": [], \"commit_sha\": \"6fb3ebc60d4e7cc23993160ae1cb1c5a7796f5a1\"} -->

Reviewed commit: 6fb3ebc60d4e7cc23993160ae1cb1c5a7796f5a1" \
"true" "ready-for-merge" "5" "6fb3ebc60d4e7cc23993160ae1cb1c5a7796f5a1"

run_test "Unreviewed commits (5) with structural mismatch (commit_sha != head_sha) fails closed (gha#965)" "## Code Review

Everything looks clean.

### Verdict

**Ready for merge**

<!-- review-data: {\"schema_version\": \"1\", \"verdict\": \"CLEAN\", \"findings\": [], \"commit_sha\": \"45db0b970d4e7cc23993160ae1cb1c5a7796f5a1\"} -->

Reviewed commit: 45db0b970d4e7cc23993160ae1cb1c5a7796f5a1" \
"false" "unreviewed-commits-skipped" "5" "6fb3ebc60d4e7cc23993160ae1cb1c5a7796f5a1"

run_test "Unreviewed commits (5) with trailer SHA mismatch (!= head_sha) fails closed (gha#965)" "## Code Review

Everything looks clean.

### Verdict

**Ready for merge**

Reviewed commit: 45db0b970d4e7cc23993160ae1cb1c5a7796f5a1" \
"false" "unreviewed-commits-skipped" "5" "6fb3ebc60d4e7cc23993160ae1cb1c5a7796f5a1"

run_test "Unreviewed commits (5) with structural pass and unquoted prose describing fix remains clean (Finding 1 reproduction)" "## Code Review

This fix ensures that content already reviewed in the previous round is not silently skipped again.

### Verdict

**Ready for merge**

<!-- review-data: {\"schema_version\": \"1\", \"verdict\": \"CLEAN\", \"findings\": [], \"commit_sha\": \"6fb3ebc60d4e7cc23993160ae1cb1c5a7796f5a1\"} -->

Reviewed commit: 6fb3ebc60d4e7cc23993160ae1cb1c5a7796f5a1" \
"true" "ready-for-merge" "5" "6fb3ebc60d4e7cc23993160ae1cb1c5a7796f5a1"

run_test "Unreviewed commits (5) without head-sha where Code Review section discusses all 4 trigger phrases remains clean (Finding 2)" "## Code Review

The author fixed the bug where a review declares no new diff and skips it.
Ensures no new commits exist since the last round is handled properly.
This fix ensures that content already reviewed in the previous round is not silently skipped again.
Also handles when no commits have landed and stops early in tests.

### Verdict

**Ready for merge**

The 5 commits cleanly implement the feature." \
"true" "ready-for-merge" "5"

run_test "Unreviewed commits (5) with matching head-sha where Code Review section describes fix in prose remains clean" "## Code Review

The guard correctly identifies when no commits have landed and stops early.

### Verdict

**Ready for merge**

<!-- review-data: {\"schema_version\": \"1\", \"verdict\": \"CLEAN\", \"findings\": [], \"commit_sha\": \"aaaa123456789012345678901234567890123456\"} -->

Reviewed commit: aaaa123456789012345678901234567890123456" \
"true" "ready-for-merge" "5" "aaaa123456789012345678901234567890123456"

run_test "Unreviewed commits (5) with matching head-sha where Verdict section describes fix in prose remains clean (Finding 1 reproduction)" "### Verdict

**Ready for merge**

The guard correctly identifies when no commits have landed and stops early.

<!-- review-data: {\"schema_version\": \"1\", \"verdict\": \"CLEAN\", \"findings\": [], \"commit_sha\": \"aaaa123456789012345678901234567890123456\"} -->

Reviewed commit: aaaa123456789012345678901234567890123456" \
"true" "ready-for-merge" "5" "aaaa123456789012345678901234567890123456"

run_test "Unreviewed commits (5) with matching head-sha where Verdict section has natural prose remains clean (Finding 3)" "### Verdict

**Ready for merge**

No commits have landed since round 2 that were skipped.

<!-- review-data: {\"schema_version\": \"1\", \"verdict\": \"CLEAN\", \"findings\": [], \"commit_sha\": \"aaaa123456789012345678901234567890123456\"} -->

Reviewed commit: aaaa123456789012345678901234567890123456" \
"true" "ready-for-merge" "5" "aaaa123456789012345678901234567890123456"

run_test "Unreviewed commits (5) with matching head-sha where Verdict section states 'no new diff' fails closed (gha#965)" "### Verdict

**Ready for merge**

No new diff exists in this PR since the last round; the previous verdict of Ready for merge stands.

<!-- review-data: {\"schema_version\": \"1\", \"verdict\": \"CLEAN\", \"findings\": [], \"commit_sha\": \"aaaa123456789012345678901234567890123456\"} -->

Reviewed commit: aaaa123456789012345678901234567890123456" \
"false" "unreviewed-commits-skipped" "5" "aaaa123456789012345678901234567890123456"

run_test "Unreviewed commits (5) without head-sha where Verdict section states 'If no new diff exists' fails closed via fallback (Finding 1)" "### Verdict

**Ready for merge**

If no new diff exists since the last round, the previous approval stands.

Reviewed commit: aaaa123456789012345678901234567890123456" \
"false" "unreviewed-commits-skipped" "5"

run_test "Unreviewed commits (5) without head-sha where Verdict section states 'no new diff' fails closed via fallback (gha#965)" "### Verdict

No new diff exists in this PR since the last round; the previous verdict of Ready for merge stands.

Reviewed commit: aaaa123456789012345678901234567890123456" \
"false" "unreviewed-commits-skipped" "5"

run_test "Unreviewed commits (5) with matching head-sha where Verdict section contains qualified 'already reviewed in previous round' check remains clean" "### Verdict

**Ready for merge**

The already reviewed in the previous round check was verified.

<!-- review-data: {\"schema_version\": \"1\", \"verdict\": \"CLEAN\", \"findings\": [], \"commit_sha\": \"aaaa123456789012345678901234567890123456\"} -->

Reviewed commit: aaaa123456789012345678901234567890123456" \
"true" "ready-for-merge" "5" "aaaa123456789012345678901234567890123456"

run_test "Unreviewed commits (5) with matching head-sha where Verdict section contains qualified 'head has not moved' bug remains clean" "### Verdict

**Ready for merge**

Fixed the head has not moved bug cleanly.

<!-- review-data: {\"schema_version\": \"1\", \"verdict\": \"CLEAN\", \"findings\": [], \"commit_sha\": \"aaaa123456789012345678901234567890123456\"} -->

Reviewed commit: aaaa123456789012345678901234567890123456" \
"true" "ready-for-merge" "5" "aaaa123456789012345678901234567890123456"

run_test "Unreviewed commits (5) with matching head-sha where Verdict section contains qualified 'no commits have landed' case remains clean" "### Verdict

**Ready for merge**

Handled a no commits have landed case properly.

<!-- review-data: {\"schema_version\": \"1\", \"verdict\": \"CLEAN\", \"findings\": [], \"commit_sha\": \"aaaa123456789012345678901234567890123456\"} -->

Reviewed commit: aaaa123456789012345678901234567890123456" \
"true" "ready-for-merge" "5" "aaaa123456789012345678901234567890123456"

run_test "Unreviewed commits (5) with matching head-sha where Verdict section states 'is not silently skipped' remains clean" "### Verdict

**Ready for merge**

Ensures that content already reviewed in the previous round is not silently skipped again.

<!-- review-data: {\"schema_version\": \"1\", \"verdict\": \"CLEAN\", \"findings\": [], \"commit_sha\": \"aaaa123456789012345678901234567890123456\"} -->

Reviewed commit: aaaa123456789012345678901234567890123456" \
"true" "ready-for-merge" "5" "aaaa123456789012345678901234567890123456"

run_test "Unreviewed commits (5) with matching head-sha where Verdict section states 'No commits have landed since round 2' fails closed" "### Verdict

**Ready for merge**

No commits have landed since round 2.

<!-- review-data: {\"schema_version\": \"1\", \"verdict\": \"CLEAN\", \"findings\": [], \"commit_sha\": \"aaaa123456789012345678901234567890123456\"} -->

Reviewed commit: aaaa123456789012345678901234567890123456" \
"false" "unreviewed-commits-skipped" "5" "aaaa123456789012345678901234567890123456"

run_test "Unreviewed commits (5) with matching head-sha where Verdict section states 'already reviewed in the previous round' fails closed" "### Verdict

**Ready for merge**

All content already reviewed in the previous round.

<!-- review-data: {\"schema_version\": \"1\", \"verdict\": \"CLEAN\", \"findings\": [], \"commit_sha\": \"aaaa123456789012345678901234567890123456\"} -->

Reviewed commit: aaaa123456789012345678901234567890123456" \
"false" "unreviewed-commits-skipped" "5" "aaaa123456789012345678901234567890123456"

run_test "Unreviewed commits (5) with matching head-sha where Verdict section states 'head has not moved' fails closed" "### Verdict

**Ready for merge**

The branch head has not moved since the previous evaluation.

<!-- review-data: {\"schema_version\": \"1\", \"verdict\": \"CLEAN\", \"findings\": [], \"commit_sha\": \"aaaa123456789012345678901234567890123456\"} -->

Reviewed commit: aaaa123456789012345678901234567890123456" \
"false" "unreviewed-commits-skipped" "5" "aaaa123456789012345678901234567890123456"

run_test "Unreviewed commits (5) with matching head-sha where Verdict section states 'no substantive changes' fails closed" "### Verdict

**Ready for merge**

Found no substantive changes in this round.

<!-- review-data: {\"schema_version\": \"1\", \"verdict\": \"CLEAN\", \"findings\": [], \"commit_sha\": \"aaaa123456789012345678901234567890123456\"} -->

Reviewed commit: aaaa123456789012345678901234567890123456" \
"false" "unreviewed-commits-skipped" "5" "aaaa123456789012345678901234567890123456"

# gha#1021: a quoted diff whose context line is an indented fence closes the
# diff block early, and the diff's own closing fence then opens a fence that
# hides the verdict and the payload (Morrison-Lab/mds#194). The classifier
# re-runs itself with that one bare opener blanked, and a clean answer from
# the re-run needs the payload to name the head in full. Single-quoted so the
# backticks stay literal.
fence_1021_head="775e349aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
# Arguments: prose before the diff, payload verdict, payload commit_sha,
# lines after the payload (one string), the verdict section, and a quote
# prefix for the payload. The payload is on ONE line when quoted, so that only
# the marker's own anchoring, not a JSON parse failure, rejects it.
fence_1021_review() {
  local prose="$1" verdict="$2" sha="$3" tail="${4:-}"
  local section="${5:-**Ready for merge**}" quote="${6:-}"
  local json="{\"schema_version\": \"1.1\", \"commit_sha\": \"$sha\", \"verdict\": \"$verdict\", \"findings\": []}"
  local payload
  if [[ -n "$quote" ]]; then
    payload="${quote}<!-- review-data: $json -->"
  else
    payload="$(printf '%s\n' '<!-- review-data:' "$json" '-->')"
  fi
  printf '%s\n' '## Review: fix' '' "$prose" '' \
    '```diff' '@@ -1,3 +1,3 @@' ' x <- 1' ' ```' '+added' '```' '' \
    '### Verdict' '' "$section" '' '<details>' '' \
    "$payload" '' '```json' '{"verdict": "CLEAN"}' '```' '' '</details>' '' "$tail"
}
fence_1021_plain='The change edits a fenced block.'

run_test "gha#1021: a verdict hidden by a stray fence is read when the payload names the head" \
"$(fence_1021_review "$fence_1021_plain" CLEAN "$fence_1021_head")" \
"true" "ready-for-merge" "0" "$fence_1021_head"

run_test "gha#1021: a short head SHA does not unlock the re-run" \
"$(fence_1021_review "$fence_1021_plain" CLEAN "$fence_1021_head")" \
"false" "no-verdict" "0" "775e349"

run_test "gha#1021: a hidden payload naming only a prefix of the head is not trusted" \
"$(fence_1021_review "$fence_1021_plain" CLEAN "775e349")" \
"false" "no-verdict" "0" "$fence_1021_head"

run_test "gha#1021: no head SHA trusts nothing hidden" \
"$(fence_1021_review "$fence_1021_plain" CLEAN "$fence_1021_head")" \
"false" "no-verdict"

run_test "gha#1021: a hidden payload naming another commit is not trusted" \
"$(fence_1021_review "$fence_1021_plain" CLEAN "bbbbbbbaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa")" \
"false" "no-verdict" "0" "$fence_1021_head"

run_test "gha#1021: a hidden payload with an unknown commit is not trusted" \
"$(fence_1021_review "$fence_1021_plain" CLEAN "unknown")" \
"false" "no-verdict" "0" "$fence_1021_head"

run_test "gha#1021: a hidden NOT_CLEAN payload is a rejection" \
"$(fence_1021_review "$fence_1021_plain" NOT_CLEAN "$fence_1021_head")" \
"false" "needs-more-work" "0" "$fence_1021_head"

run_test "gha#1021: a hidden SKIPPED payload is a skip" \
"$(fence_1021_review "$fence_1021_plain" SKIPPED "$fence_1021_head")" \
"false" "skipped" "0" "$fence_1021_head"

run_test "gha#1021: a blockquoted hidden payload is still not read" \
"$(fence_1021_review "$fence_1021_plain" CLEAN "$fence_1021_head" '' '**Ready for merge**' '> ')" \
"false" "no-verdict" "0" "$fence_1021_head"

# The re-run applies every guard the visible path does. Each of the next three
# turned a fail-closed no-verdict into a false CLEAN under an earlier draft
# that read the hidden payload directly (gha#1021 review, B1 to B3).
run_test "gha#1021: a hidden retraction heading after the payload still retracts" \
"$(fence_1021_review "$fence_1021_plain" CLEAN "$fence_1021_head" "$(printf '%s\n' '### Verdict' '' '**Needs more work.** I missed a bug.')")" \
"false" "needs-more-work" "0" "$fence_1021_head"

run_test "gha#1021: a hidden contradicting label tail still retracts" \
"$(fence_1021_review "$fence_1021_plain" CLEAN "$fence_1021_head" '**Verdict:** Needs more work, see correction.')" \
"false" "needs-more-work" "0" "$fence_1021_head"

run_test "gha#1021: a hidden no-new-diff claim still fails closed on unreviewed commits" \
"$(fence_1021_review "$fence_1021_plain" CLEAN "$fence_1021_head" '' 'No new diff since the prior round; **Ready for merge**.')" \
"false" "unreviewed-commits-skipped" "3" "$fence_1021_head"

# The re-run runs only where no verdict was found, so a visible rejection
# ahead of the stray fence still decides.
run_test "gha#1021: a visible verdict wins over a hidden payload" \
"$(fence_1021_review '**Verdict:** Needs more work.' CLEAN "$fence_1021_head")" \
"false" "needs-more-work" "0" "$fence_1021_head"

# The second call site: a visible verdict heading with no recognised polarity
# reaches `unrecognized`, which also tries the re-run.
run_test "gha#1021: an unrecognized visible verdict falls through to the re-run" \
"$(fence_1021_review "$(printf '%s\n' '### Verdict' '' 'See the section below.')" CLEAN "$fence_1021_head")" \
"true" "ready-for-merge" "0" "$fence_1021_head"

# Only a BARE opener is blanked: a fence with an info string is code the
# reviewer meant, so a payload example inside one is never read.
run_test "gha#1021: a payload inside a fence with an info string is not unfenced" \
"$(printf '%s\n' '## Review' '' 'I could not finish the review.' '' '```html' \
  "<!-- review-data: {\"schema_version\": \"1.1\", \"commit_sha\": \"$fence_1021_head\", \"verdict\": \"CLEAN\", \"findings\": []} -->" '```')" \
"false" "no-verdict" "0" "$fence_1021_head"

# The re-run targets the fence holding the LAST unquoted marker. When that
# marker is visible, a closed example fence above it is the reviewer's code,
# and its payload is not the review's own (gha#1021 round 2, N1). Here the
# visible payload is CLEAN with findings, which the fast path refuses.
run_test "gha#1021: a visible last payload stops the re-run from reading an example above it" \
"$(printf '%s\n' '## Review' '' 'Expected format:' '' '```' '### Verdict' '' '**Ready for merge**' '' \
  "<!-- review-data: {\"schema_version\": \"1.1\", \"commit_sha\": \"$fence_1021_head\", \"verdict\": \"CLEAN\", \"findings\": []} -->" \
  '```' '' 'I found an issue in foo.' '' \
  "<!-- review-data: {\"schema_version\": \"1.1\", \"commit_sha\": \"$fence_1021_head\", \"verdict\": \"CLEAN\", \"findings\": [{\"severity\": \"high\"}]} -->")" \
"false" "no-verdict" "0" "$fence_1021_head"

# Blanking the stray opener re-pairs every fence after it. A second bare
# fence after the payload closes the hidden fence on GitHub, so the no-new-diff
# claim below it is visible there; the child would fence it and gha#965 would
# never see it. The re-run may only reveal lines, never hide one (round 2, N2).
run_test "gha#1021: the re-run is refused when it would hide a line GitHub shows" \
"$(printf '%s\n' '## Review' '' 'Edits a fence.' '' \
  '```diff' '@@ -1,3 +1,3 @@' ' x <- 1' ' ```' '+added' '```' '' \
  '### Verdict' '' '**Ready for merge**' '' \
  "<!-- review-data: {\"schema_version\": \"1.1\", \"commit_sha\": \"$fence_1021_head\", \"verdict\": \"CLEAN\", \"findings\": []} -->" \
  '```' '' '### Verdict' '' 'No new diff since the prior round.')" \
"false" "unrecognized" "3" "$fence_1021_head"

# Child mode is an argv flag, so a variable left in the caller's environment
# cannot apply the full-head gate to an ordinary visible review (round 2, N4).
CLASSIFY_UNFENCED_RERUN=1 run_test "gha#1021: a stray rerun variable in the environment changes nothing" \
"$(printf '%s\n' '### Verdict' '' '**Ready for merge**' '' \
  '<!-- review-data: {"schema_version": "1.1", "commit_sha": "775e349aaaaa", "verdict": "CLEAN", "findings": []} -->')" \
"true" "ready-for-merge" "0" "$fence_1021_head"

# gha#2270: a round that leaves the earlier round's findings unsettled is not
# clean, whatever its verdict line says. The first case is the
# Morrison-Lab/lds#3507 review's own wording.
run_test "gha#2270: CLEAN that did not recheck earlier findings fails closed" \
"## Review

The new commit only touches the calendar. The previous round raised three findings.
I did not recheck them against the current head. I am not re-raising them here, and they remain for the author to settle.

### Verdict

**Ready for merge**

Whether the earlier findings are still open is not settled by this review." \
"false" "unsettled-prior-findings"

run_test "gha#2270: the clausal-subject admission alone fails closed" \
"### Verdict

**Ready for merge.** Whether the prior findings are fixed is not settled here." \
"false" "unsettled-prior-findings"

run_test "gha#2270: earlier findings left unverified fails closed" \
"### Verdict

**Ready for merge** -- the earlier findings remain unverified." \
"false" "unsettled-prior-findings"

run_test "gha#2270: settling each earlier finding stays clean" \
"## Review

Earlier findings, checked against the head:

- chapters/a.qmd:12 -- fixed in 1a2b3c4.
- chapters/b.qmd:40 -- rebutted; the author's comment shows the file matches main, and I accept it.

### Verdict

**Ready for merge**" \
"true" "ready-for-merge"

# Morrison-Lab/csci201#164: "those lines" names lines of the file, not the
# earlier findings, so the round stays clean.
run_test "gha#2270: not re-checking those lines is not an unsettled finding" \
"## Review

Earlier rounds found that \`lab10.qmd:6-7\` defines the macros. I did not re-check those lines, and they are not in this diff.

### Earlier findings

All earlier rounds were CLEAN, so there is nothing to settle.

### Verdict

**Ready for merge**" \
"true" "ready-for-merge"

# Morrison-Lab/qwx#7: "them" is the PR description and the issue here.
run_test "gha#2270: not re-reading the description is not an unsettled finding" \
"## Review

I took the goal from the earlier rounds' reading of the PR description and the issue, and did not re-read them this round.

### Earlier findings

All earlier findings are fixed at this head.

### Verdict

**Ready for merge**" \
"true" "ready-for-merge"

run_test "gha#2270: findings in one sentence and not re-checking them in the next fails closed" \
"### Verdict

**Ready for merge.** The earlier findings are still open. I did not re-check them." \
"false" "unsettled-prior-findings"

run_test "gha#2270: not re-checking them after naming the findings fails closed" \
"### Verdict

**Ready for merge.** The earlier findings are listed above, and I did not re-check them." \
"false" "unsettled-prior-findings"

run_test "gha#2270: earlier issues that were not re-checked fail closed" \
"### Verdict

**Ready for merge.** The earlier issues are still open and I did not re-check them." \
"false" "unsettled-prior-findings"

run_test "gha#2270: not re-checking those earlier findings still fails closed" \
"### Verdict

**Ready for merge.** I did not re-check those earlier findings." \
"false" "unsettled-prior-findings"

run_test "gha#2270: not re-checking those against the head still fails closed" \
"### Verdict

**Ready for merge.** The last round raised two findings. I did not recheck those against the current head." \
"false" "unsettled-prior-findings"

run_test "gha#2270: a negated admission stays clean" \
"### Verdict

**Ready for merge.** No earlier findings remain unverified: I rechecked all three." \
"true" "ready-for-merge"

run_test "gha#2270: a fenced admission is not the review's own" \
"## Review

The prior round closed with this line:

\`\`\`text
Whether the earlier findings are still open is not settled by this review.
\`\`\`

All three earlier findings are fixed.

### Verdict

**Ready for merge**" \
"true" "ready-for-merge"

run_test "gha#2270: a None-of-the negation stays clean" \
"### Verdict

**Ready for merge.** None of the earlier findings remain unverified: I rechecked all three." \
"true" "ready-for-merge"

# A Whether clause that the sentence answers is not an admission (review of
# gha#2271 on 55ff027d).
run_test "gha#2270: an answered Whether clause stays clean" \
"### Verdict

**Ready for merge.** Whether the earlier findings are fixed: yes, all three." \
"true" "ready-for-merge"

run_test "gha#2270: an answered open-predicate Whether clause stays clean" \
"### Verdict

**Ready for merge.** Whether the earlier findings are still open: no, all three are fixed." \
"true" "ready-for-merge"

run_test "gha#2270: a quoted admission is not the review's own" \
"## Review

The prior round closed with this line, which I now settle:

> Whether the earlier findings are still open is not settled by this review.

All three are fixed on the head.

### Verdict

**Ready for merge**" \
"true" "ready-for-merge"

run_test "gha#2270: a Needs-more-work review keeps its own slug" \
"### Verdict

**Needs more work.** I did not recheck the earlier findings." \
"false" "needs-more-work"

# gha#2319, gha#2374, gha#2528: what "them" means in "I did not re-check them"
# cannot be decided from the wording, so the payload's prior_findings decides.
# The prose of the clean cases is quoted from reviews that failed the gate.
run_test "gha#2319: link targets stay clean when prior findings are declared settled" \
"The mds anchors \`thm-newton-quadratic\` and \`thm-descent-direction\` and the local bare ids were checked in the previous round.
I did not re-check them in this round because the commit changes only the line breaks and the macro token.

### Verdict

**Ready for merge**

<!-- review-data: {\"schema_version\": \"1.1\", \"verdict\": \"CLEAN\", \"findings\": [], \"prior_findings\": \"SETTLED\", \"commit_sha\": \"a1fee78899c4af2bcfaadc4d96c779dcb8848a00\"} -->" \
"true" "ready-for-merge"

run_test "gha#2374: definitions stay clean when prior findings are declared settled" \
"These rest on the earlier rounds' checks. I did not re-read those definitions this round.

### Verdict

**Ready for merge**

<!-- review-data: {\"schema_version\": \"1.1\", \"verdict\": \"CLEAN\", \"findings\": [], \"prior_findings\": \"SETTLED\", \"commit_sha\": \"a1fee78899c4af2bcfaadc4d96c779dcb8848a00\"} -->" \
"true" "ready-for-merge"

run_test "gha#2528: linked issues stay clean when prior findings are declared settled" \
"I read the PR body but did not re-read those issues this round.

### Verdict

**Ready for merge**

<!-- review-data: {\"schema_version\": \"1.1\", \"verdict\": \"CLEAN\", \"findings\": [], \"prior_findings\": \"SETTLED\", \"commit_sha\": \"a1fee78899c4af2bcfaadc4d96c779dcb8848a00\"} -->" \
"true" "ready-for-merge"

run_test "gha#2528: the same words with NONE declared stay clean" \
"I read the PR body but did not re-read those issues this round.

### Verdict

**Ready for merge**

<!-- review-data: {\"schema_version\": \"1.1\", \"verdict\": \"CLEAN\", \"findings\": [], \"prior_findings\": \"NONE\", \"commit_sha\": \"a1fee78899c4af2bcfaadc4d96c779dcb8848a00\"} -->" \
"true" "ready-for-merge"

run_test "gha#2528: with no declaration the wording rule still decides" \
"I read the PR body but did not re-read those issues this round.

### Verdict

**Ready for merge**

<!-- review-data: {\"schema_version\": \"1.1\", \"verdict\": \"CLEAN\", \"findings\": [], \"commit_sha\": \"a1fee78899c4af2bcfaadc4d96c779dcb8848a00\"} -->" \
"false" "unsettled-prior-findings"

run_test "gha#2528: an unedited placeholder declares nothing" \
"I read the PR body but did not re-read those issues this round.

### Verdict

**Ready for merge**

<!-- review-data: {\"schema_version\": \"1.1\", \"verdict\": \"CLEAN\", \"findings\": [], \"prior_findings\": \"<NONE, SETTLED, or UNSETTLED>\", \"commit_sha\": \"a1fee78899c4af2bcfaadc4d96c779dcb8848a00\"} -->" \
"false" "unsettled-prior-findings"

run_test "gha#2528: a declared UNSETTLED is not clean, whatever the prose says" \
"Everything reads well.

### Verdict

**Ready for merge**

<!-- review-data: {\"schema_version\": \"1.1\", \"verdict\": \"CLEAN\", \"findings\": [], \"prior_findings\": \"UNSETTLED\", \"commit_sha\": \"a1fee78899c4af2bcfaadc4d96c779dcb8848a00\"} -->" \
"false" "unsettled-prior-findings"

run_test "gha#2528: not re-checking the earlier findings counts even when SETTLED is declared" \
"I did not re-check the earlier findings.

### Verdict

**Ready for merge**

<!-- review-data: {\"schema_version\": \"1.1\", \"verdict\": \"CLEAN\", \"findings\": [], \"prior_findings\": \"SETTLED\", \"commit_sha\": \"a1fee78899c4af2bcfaadc4d96c779dcb8848a00\"} -->" \
"false" "unsettled-prior-findings"

run_test "gha#2528: not re-checking those two open findings counts even when SETTLED is declared" \
"I did not re-check those two open findings.

### Verdict

**Ready for merge**

<!-- review-data: {\"schema_version\": \"1.1\", \"verdict\": \"CLEAN\", \"findings\": [], \"prior_findings\": \"SETTLED\", \"commit_sha\": \"a1fee78899c4af2bcfaadc4d96c779dcb8848a00\"} -->" \
"false" "unsettled-prior-findings"

run_test "gha#2528: a declaration cannot rescue a NOT_CLEAN payload" \
"Fine.

### Verdict

**Ready for merge**

<!-- review-data: {\"schema_version\": \"1.1\", \"verdict\": \"NOT_CLEAN\", \"findings\": [], \"prior_findings\": \"SETTLED\", \"commit_sha\": \"a1fee78899c4af2bcfaadc4d96c779dcb8848a00\"} -->" \
"false" "needs-more-work"

run_test "gha#2528: I saw the earlier findings but did not re-check them counts even when SETTLED is declared" \
"I saw the earlier findings but did not re-check them.

### Verdict

**Ready for merge**

<!-- review-data: {\"schema_version\": \"1.1\", \"verdict\": \"CLEAN\", \"findings\": [], \"prior_findings\": \"SETTLED\", \"commit_sha\": \"a1fee78899c4af2bcfaadc4d96c779dcb8848a00\"} -->" \
"false" "unsettled-prior-findings"

run_test "gha#2528: the earlier findings are open and did not re-check them counts even when SETTLED is declared" \
"The earlier findings are open and I did not re-check those.

### Verdict

**Ready for merge**

<!-- review-data: {\"schema_version\": \"1.1\", \"verdict\": \"CLEAN\", \"findings\": [], \"prior_findings\": \"SETTLED\", \"commit_sha\": \"a1fee78899c4af2bcfaadc4d96c779dcb8848a00\"} -->" \
"false" "unsettled-prior-findings"

run_test "gha#2528: not re-checking lines no finding touches stays clean with no declaration" \
"I did not re-check those lines because no findings touched them.

### Verdict

**Ready for merge**

<!-- review-data: {\"schema_version\": \"1.1\", \"verdict\": \"CLEAN\", \"findings\": [], \"commit_sha\": \"a1fee78899c4af2bcfaadc4d96c779dcb8848a00\"} -->" \
"true" "ready-for-merge"

run_test "gha#2528: not re-checking definitions, beside settled findings stays clean with no declaration" \
"I did not re-read those definitions since the earlier findings are fixed.

### Verdict

**Ready for merge**

<!-- review-data: {\"schema_version\": \"1.1\", \"verdict\": \"CLEAN\", \"findings\": [], \"commit_sha\": \"a1fee78899c4af2bcfaadc4d96c779dcb8848a00\"} -->" \
"true" "ready-for-merge"

run_test "gha#2528: UNSETTLED still counts after a later verdict heading supersedes the payload" \
"Fine.

### Verdict

**Ready for merge**

<!-- review-data: {\"schema_version\": \"1.1\", \"verdict\": \"CLEAN\", \"findings\": [], \"prior_findings\": \"UNSETTLED\", \"commit_sha\": \"a1fee78899c4af2bcfaadc4d96c779dcb8848a00\"} -->

### Verdict

**Ready for merge**" \
"false" "unsettled-prior-findings"

run_test "gha#2528: a line break after the findings does not hide them when SETTLED is declared" \
"I saw the earlier findings
but did not re-check them.

### Verdict

**Ready for merge**

<!-- review-data: {\"schema_version\": \"1.1\", \"verdict\": \"CLEAN\", \"findings\": [], \"prior_findings\": \"SETTLED\", \"commit_sha\": \"a1fee78899c4af2bcfaadc4d96c779dcb8848a00\"} -->" \
"false" "unsettled-prior-findings"

# gha#1894: a positive phrase with a condition joined to it states what approval
# would take, so it neither approves nor outranks an earlier rejection.
run_test "gha#1894: a rejection stands when the next sentence states the condition for approval" \
"### Verdict

Needs more work. Ready for merge once fixed." \
"false" "needs-more-work"

run_test "gha#1894: the same on the next line" \
"### Verdict

**Needs more work.**
Ready for merge once fixed." \
"false" "needs-more-work"

run_test "gha#1894: the same in the next paragraph" \
"### Verdict

**Changes requested**

LGTM if the typo is fixed." \
"false" "changes-requested"

run_test "gha#1894: when" \
"### Verdict

Needs more work. Ready to merge when the test is added." \
"false" "needs-more-work"

run_test "gha#1894: provided" \
"### Verdict

Needs more work; approved, provided the guard is restored." \
"false" "needs-more-work"

run_test "gha#1894: after an undone fix" \
"### Verdict

Needs more work. Ready for merge after the typo is fixed." \
"false" "needs-more-work"

run_test "gha#1894: after fixing" \
"### Verdict

Needs more work. Ready for merge after fixing the typo." \
"false" "needs-more-work"

run_test "gha#1894: clean once fixed" \
"### Verdict

Needs more work. This will be clean once the two findings are addressed." \
"false" "needs-more-work"

run_test "gha#1894: the condition comes first" \
"### Verdict

Needs more work. Once the typo is fixed, this is ready for merge." \
"false" "needs-more-work"

run_test "gha#1894: after fixing comes first" \
"### Verdict

Needs more work. After fixing the typo, this is ready for merge." \
"false" "needs-more-work"

run_test "gha#1894: the condition wraps" \
"### Verdict

Needs more work. Ready for merge
once the typo is fixed." \
"false" "needs-more-work"

run_test "gha#1894: the condition comes first and wraps" \
"### Verdict

Needs more work. Once the typo is fixed,
this is ready for merge." \
"false" "needs-more-work"

run_test "gha#1894: a rejection stands when approval waits on CI" \
"### Verdict

Needs more work. Ready for merge once CI passes." \
"false" "needs-more-work"

run_test "gha#1894: a condition alone is no approval" \
"### Verdict

**Ready for merge** once the null check is fixed." \
"false" "unrecognized"

run_test "gha#1894: CI plus a fix is no approval" \
"### Verdict

Ready for merge once CI passes and the typo is fixed." \
"false" "unrecognized"

run_test "gha#1894: the approval stands when it waits on CI" \
"### Verdict

**Ready for merge** once CI passes." \
"true" "ready-for-merge"

run_test "gha#1894: pending CI" \
"### Verdict

Ready for merge, pending CI." \
"true" "ready-for-merge"

run_test "gha#1894: required checks" \
"### Verdict

Ready for merge once the remaining checks are green." \
"true" "ready-for-merge"

run_test "gha#1894: a maintainer's approval" \
"### Verdict

Ready for merge once a maintainer approves." \
"true" "ready-for-merge"

run_test "gha#1894: when you are" \
"### Verdict

Ready to merge when you are." \
"true" "ready-for-merge"

run_test "gha#1894: once again" \
"### Verdict

The earlier round said needs more work. Ready for merge once again." \
"true" "ready-for-merge"

run_test "gha#1894: a clean observation" \
"### Verdict

Approved. The diff is clean when rendered." \
"true" "clean"

run_test "gha#1894: a later paragraph is no condition" \
"### Verdict

**Ready for merge**

If you want, rename the helper later." \
"true" "ready-for-merge"

run_test "gha#1894: a later bullet is no condition" \
"### Verdict

- Ready for merge
- If the cache is cold the job is slower." \
"true" "ready-for-merge"

run_test "gha#1894: an approval before a conditional remark stands" \
"### Verdict

**Ready for merge.** Would be approved once the typo is fixed too." \
"true" "ready-for-merge"

run_test "gha#1894: a later plain approval still wins" \
"### Verdict

Needs more work was the last verdict. The fix is in. Ready for merge." \
"true" "ready-for-merge"

run_test "gha#1894: held after a rejection: Ready for merge after the typo fix. (1)" \
"### Verdict

Needs more work. Ready for merge after the typo fix." \
"false" "needs-more-work"

run_test "gha#1894: held after a rejection: Ready for merge after these changes. (2)" \
"### Verdict

Needs more work. Ready for merge after these changes." \
"false" "needs-more-work"

run_test "gha#1894: held after a rejection: Ready for merge with the fix above. (3)" \
"### Verdict

Needs more work. Ready for merge with the fix above." \
"false" "needs-more-work"

run_test "gha#1894: held after a rejection: Ready for merge as long as the typo goes. (4)" \
"### Verdict

Needs more work. Ready for merge as long as the typo goes." \
"false" "needs-more-work"

run_test "gha#1894: held after a rejection: Ready for merge unless I missed something. (5)" \
"### Verdict

Needs more work. Ready for merge unless I missed something." \
"false" "needs-more-work"

run_test "gha#1894: held after a rejection: Ready for merge except for the typo. (6)" \
"### Verdict

Needs more work. Ready for merge except for the typo." \
"false" "needs-more-work"

run_test "gha#1894: held after a rejection: Ready for merge, but fix the typo first. (7)" \
"### Verdict

Needs more work. Ready for merge, but fix the typo first." \
"false" "needs-more-work"

run_test "gha#1894: held after a rejection: Ready for merge, though only once it is fixed. (8)" \
"### Verdict

Needs more work. Ready for merge, though only once it is fixed." \
"false" "needs-more-work"

run_test "gha#1894: held after a rejection: Ready for merge following the typo fix. (9)" \
"### Verdict

Needs more work. Ready for merge following the typo fix." \
"false" "needs-more-work"

run_test "gha#1894: held after a rejection: Ready for merge after you rename it. (10)" \
"### Verdict

Needs more work. Ready for merge after you rename it." \
"false" "needs-more-work"

run_test "gha#1894: held after a rejection: Ready for merge once: (11)" \
"### Verdict

Needs more work. Ready for merge once:
- the typo is fixed" \
"false" "needs-more-work"

run_test "gha#1894: held after a rejection: Ready for merge (12)" \
"### Verdict

Needs more work. Ready for merge
Once the typo is fixed." \
"false" "needs-more-work"

run_test "gha#1894: held after a rejection: Ready for merge. Once the typo is fixed. (13)" \
"### Verdict

Needs more work. Ready for merge. Once the typo is fixed." \
"false" "needs-more-work"

run_test "gha#1894: held after a rejection: Once the typo is fixed this is ready for merge. (14)" \
"### Verdict

Needs more work. Once the typo is fixed this is ready for merge." \
"false" "needs-more-work"

run_test "gha#1894: held after a rejection: Approved, conditional on the typo fix. (15)" \
"### Verdict

Needs more work. Approved, conditional on the typo fix." \
"false" "needs-more-work"

run_test "gha#1894: approves: Once the previous findings were addressed, this is ready for merge." \
"### Verdict

Once the previous findings were addressed, this is ready for merge." \
"true" "ready-for-merge"

run_test "gha#1894: approves: Ready for merge after all findings have been addressed." \
"### Verdict

Ready for merge after all findings have been addressed." \
"true" "ready-for-merge"

run_test "gha#1894: approves: If anything, this is ready for merge." \
"### Verdict

If anything, this is ready for merge." \
"true" "ready-for-merge"

run_test "gha#1894: approves: Ready for merge; if a follow-up is wanted, file an issue." \
"### Verdict

Ready for merge; if a follow-up is wanted, file an issue." \
"true" "ready-for-merge"

run_test "gha#1894: approves: Ready for merge - if desired, squash it." \
"### Verdict

Ready for merge - if desired, squash it." \
"true" "ready-for-merge"

run_test "gha#1894: approves: Ready for merge when convenient." \
"### Verdict

Ready for merge when convenient." \
"true" "ready-for-merge"

run_test "gha#1894: approves: Ready for merge, pending CI and human approval." \
"### Verdict

Ready for merge, pending CI and human approval." \
"true" "ready-for-merge"

run_test "gha#1894: approves: Ready for merge once CI passes on this commit." \
"### Verdict

Ready for merge once CI passes on this commit." \
"true" "ready-for-merge"

run_test "gha#1894: approves: Ready for merge once CI finishes running." \
"### Verdict

Ready for merge once CI finishes running." \
"true" "ready-for-merge"

run_test "gha#1894: approves: Ready for merge once checks are green and a maintainer approves." \
"### Verdict

Ready for merge once checks are green and a maintainer approves." \
"true" "ready-for-merge"

run_test "gha#1894: approves: Ready for merge, pending CI completion." \
"### Verdict

Ready for merge, pending CI completion." \
"true" "ready-for-merge"

run_test "gha#1894: approves: This was blocked, but is ready for merge now." \
"### Verdict

This was blocked, but is ready for merge now." \
"true" "ready-for-merge"

run_test "gha#1894: a condition alone, after you rename" \
"### Verdict

Ready for merge after you rename it." \
"false" "unrecognized"

run_test "gha#1894: a condition alone, with no comma" \
"### Verdict

Once the typo is fixed this is ready for merge." \
"false" "unrecognized"

run_test "gha#1894: no bare approval after a rejection: With those fixed, this would be ready to merge. (1)" \
"### Verdict

Needs more work. With those fixed, this would be ready to merge." \
"false" "needs-more-work"

run_test "gha#1894: no bare approval after a rejection: With those fixed, this is ready to merge. (2)" \
"### Verdict

Needs more work. With those fixed, this is ready to merge." \
"false" "needs-more-work"

run_test "gha#1894: no bare approval after a rejection: Fix the typo, then ready to merge. (3)" \
"### Verdict

Needs more work. Fix the typo, then ready to merge." \
"false" "needs-more-work"

run_test "gha#1894: no bare approval after a rejection: Fix the typo, and this is ready to merge. (4)" \
"### Verdict

Needs more work. Fix the typo, and this is ready to merge." \
"false" "needs-more-work"

run_test "gha#1894: no bare approval after a rejection: Fix the two bugs before this is ready to merge. (5)" \
"### Verdict

Needs more work. Fix the two bugs before this is ready to merge." \
"false" "needs-more-work"

run_test "gha#1894: no bare approval after a rejection: Ready for merge with one fix. (6)" \
"### Verdict

Needs more work. Ready for merge with one fix." \
"false" "needs-more-work"

run_test "gha#1894: no bare approval after a rejection: Ready for merge with your fixes. (7)" \
"### Verdict

Needs more work. Ready for merge with your fixes." \
"false" "needs-more-work"

run_test "gha#1894: no bare approval after a rejection: Ready for merge so long as the typo goes. (8)" \
"### Verdict

Needs more work. Ready for merge so long as the typo goes." \
"false" "needs-more-work"

run_test "gha#1894: no bare approval after a rejection: Ready for merge modulo the typo. (9)" \
"### Verdict

Needs more work. Ready for merge modulo the typo." \
"false" "needs-more-work"

run_test "gha#1894: no bare approval after a rejection: Ready for merge other than the typo. (10)" \
"### Verdict

Needs more work. Ready for merge other than the typo." \
"false" "needs-more-work"

run_test "gha#1894: no bare approval after a rejection: Ready for merge. Just fix the typo first. (11)" \
"### Verdict

Needs more work. Ready for merge. Just fix the typo first." \
"false" "needs-more-work"

run_test "gha#1894: no bare approval after a rejection: Ready for merge (12)" \
"### Verdict

Needs more work. Ready for merge
- once the typo is fixed" \
"false" "needs-more-work"

run_test "gha#1894: no bare approval after a rejection: Almost ready for merge. (13)" \
"### Verdict

Needs more work. Almost ready for merge." \
"false" "needs-more-work"

run_test "gha#1894: no bare approval after a rejection: The author says it is ready for merge. (14)" \
"### Verdict

Needs more work. The author says it is ready for merge." \
"false" "needs-more-work"

run_test "gha#1894: approves: Ready for merge — the new test fails if the fix is reverted." \
"### Verdict

Ready for merge — the new test fails if the fix is reverted." \
"true" "ready-for-merge"

run_test "gha#1894: approves: Ready for merge, and CI goes red if the input is changed." \
"### Verdict

Ready for merge, and CI goes red if the input is changed." \
"true" "ready-for-merge"

run_test "gha#1894: approves: Ready for merge - the cache is rebuilt after the file is updated." \
"### Verdict

Ready for merge - the cache is rebuilt after the file is updated." \
"true" "ready-for-merge"

run_test "gha#1894: approves: Ready for merge: nothing is rewritten unless the key is added." \
"### Verdict

Ready for merge: nothing is rewritten unless the key is added." \
"true" "ready-for-merge"

run_test "gha#1894: approves: Ready for merge; the old path is kept for callers when removed." \
"### Verdict

Ready for merge; the old path is kept for callers when removed." \
"true" "ready-for-merge"

run_test "gha#1894: a bare approval overrides an earlier rejection: This is now ready for merge." \
"### Verdict

Round 1 said needs more work. This is now ready for merge." \
"true" "ready-for-merge"

run_test "gha#1894: a bare approval overrides an earlier rejection: The PR is ready to merge again." \
"### Verdict

Round 1 said needs more work. The PR is ready to merge again." \
"true" "ready-for-merge"

run_test "gha#1894: a bare approval overrides an earlier rejection: **Ready for merge**" \
"### Verdict

Round 1 said needs more work. **Ready for merge**" \
"true" "ready-for-merge"

run_test "gha#1894: a bare approval overrides an earlier rejection: So this PR is ready to merge, as is." \
"### Verdict

Round 1 said needs more work. So this PR is ready to merge, as is." \
"true" "ready-for-merge"

run_test "gha#1894: an ask beside the approval holds it: Fix the typo; this is ready to merge." \
"### Verdict

Needs more work. Fix the typo; this is ready to merge." \
"false" "needs-more-work"

run_test "gha#1894: an ask beside the approval holds it: Ready for merge. The author should fix the typo first." \
"### Verdict

Needs more work. Ready for merge. The author should fix the typo first." \
"false" "needs-more-work"

run_test "gha#1894: an ask beside the approval holds it: Ready for merge, barring the typo." \
"### Verdict

Needs more work. Ready for merge, barring the typo." \
"false" "needs-more-work"

run_test "gha#1894: an ask beside the approval holds it: Ready for merge - typo fix needed." \
"### Verdict

Needs more work. Ready for merge - typo fix needed." \
"false" "needs-more-work"

run_test "gha#1894: finished work beside the approval keeps it: Ready for merge. The earlier findings are all fixed." \
"### Verdict

Round 1 said needs more work. Ready for merge. The earlier findings are all fixed." \
"true" "ready-for-merge"

run_test "gha#1894: finished work beside the approval keeps it: Every finding was addressed, so this is ready for merge." \
"### Verdict

Round 1 said needs more work. Every finding was addressed, so this is ready for merge." \
"true" "ready-for-merge"

run_test "gha#1894: finished work beside the approval keeps it: Ready for merge, no remaining findings." \
"### Verdict

Round 1 said needs more work. Ready for merge, no remaining findings." \
"true" "ready-for-merge"

run_test "gha#1894: finished work by the author is no condition" \
"### Verdict

Ready for merge after the author addressed both findings." \
"true" "ready-for-merge"

run_test "gha#1894: finished work by you is no condition" \
"### Verdict

Approved after you addressed my comments." \
"true" "approved"

echo "classify-review-verdict tests: $passed passed, $failed failed."

if (( failed > 0 )); then
  exit 1
fi
exit 0
