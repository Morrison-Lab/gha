#!/usr/bin/env bash
# Offline tests for compute-incremental-range.sh (gha#709, gha#717).
#
# The load-bearing case is the SHALLOW clone: claude-code-review.yml checks
# out at fetch-depth: 1, so without the script's deepen loop the prior
# reviewed commit is unreachable and the feature is inert on every real
# round -- which is what gha#717's review round 1 measured against the
# first, inline implementation. The full-clone case alone cannot see that
# regression, so if this suite is ever trimmed, keep the shallow one.
#
# Throwaway git repos are generated in $TMPDIR per the restore-workflows
# suite's precedent; nothing is committed.
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
script="$here/../compute-incremental-range.sh"

tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT

GIT="git -c user.email=t@e.st -c user.name=t -c init.defaultBranch=main"  # phi-allow: synthetic fixture identity

# --- origin repo with five commits ---------------------------------------
origin="$tmp/origin"
mkdir -p "$origin"
( cd "$origin"
  $GIT init -q
  for i in 1 2 3 4 5; do
    echo "content $i" > "file$i.txt"
    $GIT add "file$i.txt"
    $GIT commit -q -m "subject-c$i"
  done
)
sha_of() { ( cd "$origin" && $GIT rev-parse "$1" ); }
C3=$(sha_of HEAD~2)
C5=$(sha_of HEAD)

comments_for() {
  # $1 = SHA to embed; writes a one-comment JSON array naming it.
  local sha="$1" out="$2"
  jq -n --arg sha "$sha" '[{
    "user": {"login": "github-actions[bot]"},
    "body": ("**Claude finished review**\n### Verdict\nReady for merge\n\nReviewed commit: " + $sha)
  }]' > "$out"
}

failures=0
check() {
  local label="$1" want="$2" got="$3"
  if [ "$want" != "$got" ]; then
    echo "FAIL: $label" >&2
    printf '  want: %s\n  got:  %s\n' "$want" "$got" >&2
    failures=$((failures + 1))
  else
    echo "pass  $label"
  fi
}

run_in() {
  # $1 = worktree dir, $2 = comments file; stdout captured.
  ( cd "$1" && bash "$script" "$2" )
}

# 1. Full clone: range c3..c5 lists c4 and c5, not c3.
full="$tmp/full"
$GIT clone -q "file://$origin" "$full"
comments_for "$C3" "$tmp/comments-c3.json"
out=$(run_in "$full" "$tmp/comments-c3.json")
check "full clone: section header present" "yes" "$(grep -q 'What changed since the last review round' <<<"$out" && echo yes || echo no)"
check "full clone: lists subject-c4" "yes" "$(grep -q 'subject-c4' <<<"$out" && echo yes || echo no)"
check "full clone: lists subject-c5" "yes" "$(grep -q 'subject-c5' <<<"$out" && echo yes || echo no)"
check "full clone: does not list subject-c3" "no" "$(grep -q 'subject-c3' <<<"$out" && echo yes || echo no)"
check "full clone: diffstat names file4" "yes" "$(grep -q 'file4.txt' <<<"$out" && echo yes || echo no)"

# 2. SHALLOW clone (depth 1): the deepen loop must make the range reachable.
shallow="$tmp/shallow"
$GIT clone -q --depth 1 "file://$origin" "$shallow"
check "shallow precondition: prior unreachable before the script runs" "no" \
  "$(cd "$shallow" && git cat-file -e "$C3" 2>/dev/null && echo yes || echo no)"
out=$(DEEPEN_STEP=1 run_in "$shallow" "$tmp/comments-c3.json")
check "shallow clone: deepen loop reaches the prior and lists subject-c4" "yes" "$(grep -q 'subject-c4' <<<"$out" && echo yes || echo no)"
check "shallow clone: lists subject-c5" "yes" "$(grep -q 'subject-c5' <<<"$out" && echo yes || echo no)"

# 2b. PR-MERGE-REF topology (the PRIMARY production case): the checkout is
#     a refs/pull/<n>/merge commit on no branch, with actions/checkout's
#     narrow fetch refspec, fetched at depth 1. What this case PINS is that
#     the script works on that topology at all. What it cannot pin is the
#     explicit-SHA-vs-bare deepen distinction the script's own comment
#     records (gha#717 review round 2): a local file:// server deepens along
#     any advertised ref, so the bare form passes here while failing against
#     GitHub's server, where the failure was measured empirically. Per
#     fixtures-are-not-evidence, do not read this fixture as proof either
#     way about that server-side behavior.
( cd "$origin"
  $GIT branch feature HEAD~1 >/dev/null 2>&1 || true
  merge_tree=$($GIT rev-parse 'HEAD^{tree}')
  merge_sha=$($GIT commit-tree "$merge_tree" -p HEAD~1 -p HEAD -m "Merge pull request #1")
  $GIT update-ref refs/pull/1/merge "$merge_sha"
  $GIT config uploadpack.allowReachableSHA1InWant true
)
prmerge="$tmp/prmerge"
mkdir -p "$prmerge"
( cd "$prmerge"
  $GIT init -q
  $GIT remote add origin "file://$origin"
  # actions/checkout REPLACES the default fetch refspec with the narrow
  # merge-ref one; mirror that, or a bare deepen can reach the prior via
  # refs/heads/* here when it cannot in production.
  $GIT config remote.origin.fetch '+refs/pull/1/merge:refs/remotes/pull/1/merge'
  $GIT fetch -q --depth=1 origin
  $GIT checkout -q --detach refs/remotes/pull/1/merge
)
check "pr-merge precondition: prior unreachable before the script runs" "no" \
  "$(cd "$prmerge" && git cat-file -e "$C3" 2>/dev/null && echo yes || echo no)"
out=$(DEEPEN_STEP=1 run_in "$prmerge" "$tmp/comments-c3.json")
check "pr-merge-ref checkout: deepen reaches the prior and lists subject-c4" "yes" "$(grep -q 'subject-c4' <<<"$out" && echo yes || echo no)"
check "pr-merge-ref checkout: lists subject-c5" "yes" "$(grep -q 'subject-c5' <<<"$out" && echo yes || echo no)"

# 3. DEEPEN_MAX bounds the loop: a cap too small to reach the prior stops
#    rather than looping or failing, and fails closed (gha#1010): the
#    section says the boundary is unreachable and the count is nonzero.
shallow2="$tmp/shallow2"
$GIT clone -q --depth 1 "file://$origin" "$shallow2"
cap_count="$tmp/cap-count.txt"
out=$(cd "$shallow2" && DEEPEN_STEP=1 DEEPEN_MAX=1 bash "$script" "$tmp/comments-c3.json" "" "$cap_count")
check "deepen cap hit: says the boundary is unreachable" "yes" "$(grep -q 'Previous review boundary unreachable' <<<"$out" && echo yes || echo no)"
check "deepen cap hit: count is nonzero (fail closed)" "1" "$(cat "$cap_count")"

# 4. Prior == head: emits nothing.
comments_for "$C5" "$tmp/comments-c5.json"
out=$(run_in "$full" "$tmp/comments-c5.json")
check "prior == head: emits nothing" "" "$out"

# 5. Empty comment array: emits nothing.
echo '[]' > "$tmp/comments-empty.json"
out=$(run_in "$full" "$tmp/comments-empty.json")
check "no comments: emits nothing" "" "$out"

# 6. Verdict comment with no Reviewed-commit line: an earlier round exists
#    but names no boundary, so the script fails closed (gha#1032).
jq -n '[{"user": {"login": "github-actions[bot]"},
        "body": "**Claude finished review**\n### Verdict\nReady for merge"}]' \
  > "$tmp/comments-nosha.json"
nosha_count="$tmp/nosha-count.txt"
nosha_shas="$tmp/nosha-shas.txt"
echo stale > "$nosha_shas"
out=$(cd "$full" && bash "$script" "$tmp/comments-nosha.json" "" "$nosha_count" "" "" "$nosha_shas")
check "no Reviewed-commit line: says there is no usable boundary" "yes" "$(grep -q 'No usable review boundary' <<<"$out" && echo yes || echo no)"
check "no Reviewed-commit line: count is nonzero (fail closed)" "1" "$(cat "$nosha_count")"
check "no Reviewed-commit line: shas file is empty, so no exact range (gha#2871)" "" "$(cat "$nosha_shas")"

# 7. Non-bot author: excluded from the population, so nothing is emitted --
#    a human quoting a Reviewed-commit line must not steer the range.
jq -n --arg sha "$C3" '[{
  "user": {"login": "some-human"},
  "body": ("### Verdict\nReady\n\nReviewed commit: " + $sha)
}]' > "$tmp/comments-human.json"
out=$(run_in "$full" "$tmp/comments-human.json")
check "human-authored comment: emits nothing" "" "$out"

# 8. Orphaned prior (full clone, valid-shaped SHA not in history), the
#    force-push case: fails closed with a nonzero count, so a "no new
#    content" claim this round is classified unreviewed-commits-skipped
#    (gha#1010). The count file's 0 here is what disabled that guard.
comments_for "0123456789abcdef0123456789abcdef01234567" "$tmp/comments-orphan.json"
orphan_count="$tmp/orphan-count.txt"
out=$(cd "$full" && bash "$script" "$tmp/comments-orphan.json" "" "$orphan_count")
check "orphaned prior: says the boundary is unreachable" "yes" "$(grep -q 'Previous review boundary unreachable' <<<"$out" && echo yes || echo no)"
check "orphaned prior: asks for the full diff" "yes" "$(grep -q "review the PR's full diff" <<<"$out" && echo yes || echo no)"
check "orphaned prior: count is nonzero (fail closed)" "1" "$(cat "$orphan_count")"

# 8b. Force-push topology: a real reviewed commit rewritten away. The prior
#     exists in the object store (fetched earlier) but is not an ancestor of
#     the new head, which is the shape a force-push leaves.
fp="$tmp/forcepush"
$GIT clone -q "file://$origin" "$fp"
( cd "$fp"
  $GIT checkout -q -b rewritten HEAD~2
  echo rewritten > rewritten.txt
  $GIT add rewritten.txt
  $GIT commit -q -m "subject-rewritten"
)
FP_HEAD=$(cd "$fp" && git rev-parse HEAD)
comments_for "$C5" "$tmp/comments-fp.json"
fp_count="$tmp/fp-count.txt"
fp_shas="$tmp/fp-shas.txt"
echo stale > "$fp_shas"
out=$(cd "$fp" && bash "$script" "$tmp/comments-fp.json" "$FP_HEAD" "$fp_count" "" "" "$fp_shas")
check "force-pushed prior (present but not an ancestor): says the boundary is unreachable" "yes" "$(grep -q 'Previous review boundary unreachable' <<<"$out" && echo yes || echo no)"
check "force-pushed prior: count is nonzero (fail closed)" "1" "$(cat "$fp_count")"
check "force-pushed prior: shas file is empty, so no exact range (gha#2871)" "" "$(cat "$fp_shas")"

# 9. The review history is unknown (gha#1032): a missing file, an empty
#    one (what the workflow writes when fetching the comments failed), and
#    one that is not a JSON array each fail closed with a count of 1, and
#    exit 0. Before gha#1032 a failed fetch wrote an empty array, read as a
#    first round, and left the count at 0.
: > "$tmp/comments-emptyfile.json"
echo '{"message": "Bad credentials"}' > "$tmp/comments-object.json"
echo '[{"user": ' > "$tmp/comments-truncated.json"
for variant in does-not-exist emptyfile object truncated; do
  f="$tmp/comments-$variant.json"
  [ "$variant" = does-not-exist ] && f="$tmp/does-not-exist.json"
  cf="$tmp/unknown-count-$variant.txt"
  rc=0
  out=$(cd "$full" && bash "$script" "$f" "" "$cf") || rc=$?
  check "unknown history ($variant): exits 0" "0" "$rc"
  check "unknown history ($variant): says the comments could not be read" "yes" "$(grep -q 'comments could not be read' <<<"$out" && echo yes || echo no)"
  check "unknown history ($variant): count is nonzero (fail closed)" "1" "$(cat "$cf")"
done

# 9b. Every earlier bot verdict was skipped or claimed no new content
#     (gha#1032): no usable boundary, so fail closed rather than read the
#     PR as a first round. The second comment's no-diff claim is a pattern
#     case 10 below pins as skipped.
jq -n --arg c3 "$C3" '[
  {
    "user": {"login": "github-actions[bot]"},
    "body": ("### Verdict\n\n**Skipped**\n\n<!-- review-data: {\"schema_version\": \"1\", \"verdict\": \"SKIPPED\", \"findings\": [], \"commit_sha\": \"" + $c3 + "\"} -->\n\nReviewed commit: " + $c3)
  },
  {
    "user": {"login": "github-actions[bot]"},
    "body": ("### Verdict\nReady for merge\n\nNo new commits have been made since the last review.\n\nReviewed commit: " + $c3)
  }
]' > "$tmp/comments-all-unusable.json"
cf="$tmp/all-unusable-count.txt"
out=$(cd "$full" && bash "$script" "$tmp/comments-all-unusable.json" "" "$cf")
check "all earlier verdicts unusable: says there is no usable boundary" "yes" "$(grep -q 'No usable review boundary' <<<"$out" && echo yes || echo no)"
check "all earlier verdicts unusable: count is nonzero (fail closed)" "1" "$(cat "$cf")"

# 9c. The negative control: a bot comment that is not a verdict (a preview
#     link) does not make an earlier round, so the PR is still a first
#     round, and the count stays 0 with nothing emitted.
jq -n '[{"user": {"login": "github-actions[bot]"}, "body": "Preview available at https://example.invalid/"}]' \
  > "$tmp/comments-nonverdict.json"
cf="$tmp/nonverdict-count.txt"
out=$(cd "$full" && bash "$script" "$tmp/comments-nonverdict.json" "" "$cf")
check "non-verdict bot comment only: emits nothing" "" "$out"
check "non-verdict bot comment only: count stays 0" "0" "$(cat "$cf")"

# 10. Restated clean / "no new diff" comment skipped (gha#965).
# Comment 1 is genuine on C3; comment 2 is on C4 claiming no new diff.
# The script must skip comment 2, select C3 as prior, and list C4 and C5.
C4=$(sha_of HEAD~1)
jq -n --arg c3 "$C3" --arg c4 "$C4" '[
  {
    "user": {"login": "github-actions[bot]"},
    "body": ("### Verdict\nReady for merge\n\nReviewed commit: " + $c3)
  },
  {
    "user": {"login": "github-actions[bot]"},
    "body": ("### Verdict\nReady for merge\n\nAll changes in this PR were reviewed in the previous round. No new commits or modifications have been made since the last review.\n\nReviewed commit: " + $c4)
  }
]' > "$tmp/comments-restated.json"
out=$(run_in "$full" "$tmp/comments-restated.json")
check "restated comment skipped: lists subject-c4" "yes" "$(grep -q 'subject-c4' <<<"$out" && echo yes || echo no)"
check "restated comment skipped: lists subject-c5" "yes" "$(grep -q 'subject-c5' <<<"$out" && echo yes || echo no)"
check "restated comment skipped: mandatory requirement mentions 2 unreviewed commit(s)" "yes" "$(grep -q '2 unreviewed commit(s)' <<<"$out" && echo yes || echo no)"

# 11. Explicit head-sha passed as argument 2 bounds the range to C4.
out=$(cd "$full" && bash "$script" "$tmp/comments-c3.json" "$C4")
check "explicit head-sha: lists subject-c4" "yes" "$(grep -q 'subject-c4' <<<"$out" && echo yes || echo no)"
check "explicit head-sha: does not list subject-c5" "no" "$(grep -q 'subject-c5' <<<"$out" && echo yes || echo no)"

# 12. Count-file passed as argument 3 records the commit count.
count_file="$tmp/commit-count.txt"
shas_file="$tmp/commit-shas.txt"
( cd "$full" && bash "$script" "$tmp/comments-c3.json" "$C5" "$count_file" "" "" "$shas_file" ) >/dev/null
count_val=$(cat "$count_file" 2>/dev/null || echo "")
check "count-file records commit count 2" "2" "$count_val"
# 12b. The shas file (argument 6) lists exactly the counted commits (gha#2871).
check "shas-file lists c4 and c5, the counted commits" "$(printf '%s\n' "$C4" "$C5" | sort)" "$(sort "$shas_file")"

# 13. Merge commit excluded from log and count via --no-merges (gha#965).
mergerepo="$tmp/mergerepo"
$GIT clone -q "file://$origin" "$mergerepo"
( cd "$mergerepo"
  $GIT checkout -q -b side HEAD~2
  echo "side content" > "side.txt"
  $GIT add "side.txt"
  $GIT commit -q -m "subject-side"
  $GIT checkout -q main
  $GIT merge -q --no-ff side -m "Merge branch side"
)
HEAD_MERGE=$(cd "$mergerepo" && $GIT rev-parse HEAD)
merge_count_file="$tmp/merge-count.txt"
out=$(cd "$mergerepo" && bash "$script" "$tmp/comments-c3.json" "$HEAD_MERGE" "$merge_count_file")
log_block=$(sed -n '/^    \$ git log/,/^$/p' <<<"$out")
check "merge commit not listed in log" "no" "$(grep -q 'Merge branch side' <<<"$log_block" && echo yes || echo no)"
check "clean merge listed only in the merge check, as matching git's merge" "yes" \
  "$(grep -A1 'Merge branch side' <<<"$out" | grep -qF "(matches git's automatic merge of its parents)" && echo yes || echo no)"
check "merge count excludes merge commit (c4, c5, side = 3)" "3" "$(cat "$merge_count_file")"
# 13b. A clean merge leaves the range exact: the shas file lists the three
#      counted non-merge commits and not the merge (gha#2871).
merge_shas_file="$tmp/merge-shas.txt"
( cd "$mergerepo" && bash "$script" "$tmp/comments-c3.json" "$HEAD_MERGE" "" "" "" "$merge_shas_file" ) >/dev/null
check "clean merge: shas file holds the 3 counted commits" "3" "$(wc -l < "$merge_shas_file" | tr -d ' ')"
check "clean merge: shas file leaves out the merge commit" "no" "$(grep -qx "$HEAD_MERGE" "$merge_shas_file" && echo yes || echo no)"

# 14. Skipped review comment with structured payload skipped (gha#965).
jq -n --arg c3 "$C3" --arg c4 "$C4" '[
  {
    "user": {"login": "github-actions[bot]"},
    "body": ("### Verdict\nReady for merge\n\nReviewed commit: " + $c3)
  },
  {
    "user": {"login": "github-actions[bot]"},
    "body": ("### Verdict\n\n**Skipped**\n\n<!-- review-data: {\"schema_version\": \"1\", \"verdict\": \"SKIPPED\", \"findings\": [], \"commit_sha\": \"" + $c4 + "\"} -->\n\nReviewed commit: " + $c4)
  }
]' > "$tmp/comments-skipped.json"
out=$(run_in "$full" "$tmp/comments-skipped.json")
check "skipped payload comment skipped: lists subject-c4" "yes" "$(grep -q 'subject-c4' <<<"$out" && echo yes || echo no)"
check "skipped payload comment skipped: lists subject-c5" "yes" "$(grep -q 'subject-c5' <<<"$out" && echo yes || echo no)"
check "skipped payload comment skipped: mandatory requirement mentions 2 unreviewed commit(s)" "yes" "$(grep -q '2 unreviewed commit(s)' <<<"$out" && echo yes || echo no)"

# 15. Comment discussing "no new diff" in code span or blockquote is NOT skipped (gha#965).
jq -n --arg c4 "$C4" '[
  {
    "user": {"login": "github-actions[bot]"},
    "body": ("### Verdict\nReady for merge\n\nReviewed all changes. The author added protection against `no new diff` claims.\n\nReviewed commit: " + $c4)
  }
]' > "$tmp/comments-codespan.json"
out=$(run_in "$full" "$tmp/comments-codespan.json")
check "codespan no-diff comment not skipped: does not list subject-c4" "no" "$(grep -q 'subject-c4' <<<"$out" && echo yes || echo no)"
check "codespan no-diff comment not skipped: lists subject-c5" "yes" "$(grep -q 'subject-c5' <<<"$out" && echo yes || echo no)"

# 16. Comment discussing 'no new diff' in single-quoted prose is NOT skipped (gha#965).
jq -n --arg c4 "$C4" '[
  {
    "user": {"login": "github-actions[bot]"},
    "body": ("### Verdict\nReady for merge\n\nThe author fixed the bug where a review declares '\''no new diff'\''.\n\nReviewed commit: " + $c4)
  }
]' > "$tmp/comments-singlequote.json"
out=$(run_in "$full" "$tmp/comments-singlequote.json")
check "single-quote no-diff comment not skipped: does not list subject-c4" "no" "$(grep -q 'subject-c4' <<<"$out" && echo yes || echo no)"
check "single-quote no-diff comment not skipped: lists subject-c5" "yes" "$(grep -q 'subject-c5' <<<"$out" && echo yes || echo no)"

# 17. Comment discussing 'a no new diff claim' in unquoted plain prose is NOT skipped (gha#965).
jq -n --arg c4 "$C4" '[
  {
    "user": {"login": "github-actions[bot]"},
    "body": ("### Verdict\nReady for merge\n\nThe author fixed the bug where a review declares a no new diff claim.\n\nReviewed commit: " + $c4)
  }
]' > "$tmp/comments-unquoted-prose.json"
out=$(run_in "$full" "$tmp/comments-unquoted-prose.json")
check "unquoted-prose no-diff comment not skipped: does not list subject-c4" "no" "$(grep -q 'subject-c4' <<<"$out" && echo yes || echo no)"
check "unquoted-prose no-diff comment not skipped: lists subject-c5" "yes" "$(grep -q 'subject-c5' <<<"$out" && echo yes || echo no)"

# 18. Comment with pre-heading no-diff claim IS skipped (gha#965).
jq -n --arg c3 "$C3" --arg c4 "$C4" '[
  {
    "user": {"login": "github-actions[bot]"},
    "body": ("### Verdict\nReady for merge\n\nReviewed commit: " + $c3)
  },
  {
    "user": {"login": "github-actions[bot]"},
    "body": ("## Code Review\n\nNo new diff exists in this PR since the last round.\n\nReviewed commit: " + $c4)
  }
]' > "$tmp/comments-preheading-no-diff.json"
out=$(run_in "$full" "$tmp/comments-preheading-no-diff.json")
check "pre-heading no-diff comment skipped: lists subject-c4" "yes" "$(grep -q 'subject-c4' <<<"$out" && echo yes || echo no)"
check "pre-heading no-diff comment skipped: lists subject-c5" "yes" "$(grep -q 'subject-c5' <<<"$out" && echo yes || echo no)"

# 19. Comment discussing qualified trigger phrases is NOT skipped (gha#965).
jq -n --arg c4 "$C4" '[
  {
    "user": {"login": "github-actions[bot]"},
    "body": ("## Code Review\n\nVerified the already reviewed in the previous round check and fixed the head has not moved bug.\n\n### Verdict\nReady for merge\n\nReviewed commit: " + $c4)
  }
]' > "$tmp/comments-qualified-phrases.json"
out=$(run_in "$full" "$tmp/comments-qualified-phrases.json")
check "qualified phrases comment not skipped: does not list subject-c4" "no" "$(grep -q 'subject-c4' <<<"$out" && echo yes || echo no)"
check "qualified phrases comment not skipped: lists subject-c5" "yes" "$(grep -q 'subject-c5' <<<"$out" && echo yes || echo no)"

# 20. Comment with unqualified no-diff claim in Verdict section IS skipped (gha#965).
jq -n --arg c3 "$C3" --arg c4 "$C4" '[
  {
    "user": {"login": "github-actions[bot]"},
    "body": ("### Verdict\nReady for merge\n\nReviewed commit: " + $c3)
  },
  {
    "user": {"login": "github-actions[bot]"},
    "body": ("### Verdict\nNo new diff exists since the last round.\n\nReviewed commit: " + $c4)
  }
]' > "$tmp/comments-verdict-no-diff.json"
out=$(run_in "$full" "$tmp/comments-verdict-no-diff.json")
check "verdict no-diff comment skipped: lists subject-c4" "yes" "$(grep -q 'subject-c4' <<<"$out" && echo yes || echo no)"
check "verdict no-diff comment skipped: lists subject-c5" "yes" "$(grep -q 'subject-c5' <<<"$out" && echo yes || echo no)"

# 21-34. Base-branch commits merged into the PR branch are not unreviewed
#        PR commits (observed on Morrison-Lab/lds#369). The PR branch merges
#        main ("Update branch") after a reviewed round, so PRIOR..HEAD holds
#        main's squash merges of OTHER PRs. Counting them made every later
#        round's truthful "no new content" verdict fail closed as
#        unreviewed-commits-skipped, and such a round stamps no boundary, so
#        the PR could never go green. Only commits NOT reachable from the
#        base are PR content -- and only when the base is the default branch
#        (arg 5); every other case keeps the old count (fail closed).
has() { grep -qF -- "$1" <<<"$2" && echo yes || echo no; }
borigin="$tmp/borigin"
mkdir -p "$borigin"
( cd "$borigin"
  $GIT init -q
  echo base > base.txt; $GIT add base.txt; $GIT commit -q -m "subject-base0"
  $GIT checkout -q -b feature
  echo f1 > f1.txt; $GIT add f1.txt; $GIT commit -q -m "subject-pr-own-1"
  $GIT checkout -q main
  echo m1 > m1.txt; $GIT add m1.txt; $GIT commit -q -m "subject-main-squash-1"
  echo m2 > m2.txt; $GIT add m2.txt; $GIT commit -q -m "subject-main-squash-2"
  $GIT checkout -q feature
  $GIT merge -q --no-ff main -m "Merge branch 'main' into feature"
  # main moves on after the update, as it did on lds#369.
  $GIT checkout -q main
  echo m3 > m3.txt; $GIT add m3.txt; $GIT commit -q -m "subject-main-squash-3"
  # A branch the PR author controls, holding a commit no round reviewed.
  $GIT branch stage feature
  $GIT config uploadpack.allowReachableSHA1InWant true
)
bsha() { ( cd "$borigin" && $GIT rev-parse "$1" ); }
B_PRIOR=$(bsha feature^1)        # the reviewed PR commit, before the merge
B_MERGED=$(bsha feature)         # head after "Update branch"
comments_for "$B_PRIOR" "$tmp/comments-bprior.json"

bfull="$tmp/bfull"
$GIT clone -q "file://$borigin" "$bfull"
( cd "$bfull" && $GIT checkout -q --detach "$B_MERGED" )
brun() {
  # $1 = checkout dir, $2 = head, $3 = count file, then base-ref, default-branch.
  local dir="$1" head="$2" cf="$3"; shift 3
  ( cd "$dir" && bash "$script" "$tmp/comments-bprior.json" "$head" "$cf" "$@" )
}

# 21. Control: with no base ref the two main commits still count (the
#     pre-fix behaviour, kept as the fail-closed default).
cf="$tmp/bcount-nobase.txt"
brun "$bfull" "$B_MERGED" "$cf" >/dev/null
check "base merge, no base ref: main commits still counted (fail closed)" "2" "$(cat "$cf")"

# 22. Base = default branch: zero unreviewed PR commits, and the section
#     names the base commits by the base tip SHA, which resolves here.
cf="$tmp/bcount-base.txt"
out=$(brun "$bfull" "$B_MERGED" "$cf" main main)
B_TIP8=$(bsha main | cut -c1-8)
check "base merge: base-branch commits not counted as unreviewed" "0" "$(cat "$cf")"
check "base merge: names the base-branch commits as excluded" "yes" "$(has 'subject-main-squash-1' "$out")"
check "base merge: says how many base commits were excluded" "yes" "$(has "also holds 2 commit(s) already on \`main\`" "$out")"
check "base merge: cites the base tip SHA" "yes" "$(has "at \`$B_TIP8\`" "$out")"
check "base merge: no mandatory-review demand for base commits" "no" "$(has 'Mandatory review requirement' "$out")"

# 23. A genuine PR commit after the merge is still counted and listed; the
#     base commits are not, and the printed command runs in the checkout.
( cd "$borigin"
  $GIT checkout -q feature
  echo f2 > f2.txt; $GIT add f2.txt; $GIT commit -q -m "subject-pr-own-2"
  $GIT checkout -q main
)
B_OWN2=$(bsha feature)
( cd "$bfull" && $GIT fetch -q origin && $GIT checkout -q --detach "$B_OWN2" )
cf="$tmp/bcount-own2.txt"
out=$(brun "$bfull" "$B_OWN2" "$cf" main main)
check "base merge + own commit: only the PR's own commit counts" "1" "$(cat "$cf")"
check "base merge + own commit: lists subject-pr-own-2 for review" "yes" "$(has 'subject-pr-own-2' "$out")"
check "base merge + own commit: still demands review of it" "yes" "$(has 'Mandatory review requirement:** 1 unreviewed' "$out")"
log_cmd=$(sed -n 's/^    \$ \(git log --oneline .*\)$/\1/p' <<<"$out")
check "base merge + own commit: printed log command names the base tip SHA" "yes" "$(has "--not $B_TIP8" "$log_cmd")"
check "base merge + own commit: printed log command runs in the checkout" "yes" \
  "$( (cd "$bfull" && eval "$log_cmd") 2>/dev/null | grep -q 'subject-pr-own-2' && echo yes || echo no)"

# 24. Base refs that must not exclude anything keep the full count.
cf="$tmp/bcount-badbase.txt"
brun "$bfull" "$B_MERGED" "$cf" no-such-branch no-such-branch >/dev/null
check "unfetchable base ref: fails closed to the full count" "2" "$(cat "$cf")"
cf="$tmp/bcount-malformed.txt"
brun "$bfull" "$B_MERGED" "$cf" 'bad..name' 'bad..name' >/dev/null
check "malformed base ref (check-ref-format): fails closed to the full count" "2" "$(cat "$cf")"
cf="$tmp/bcount-nodefault.txt"
brun "$bfull" "$B_MERGED" "$cf" main >/dev/null
check "default branch unknown: fails closed to the full count" "2" "$(cat "$cf")"

# 25. A stacked PR (base `stage`, not the default branch) still excludes
#     the default branch's commits: it merges main through its base too, and
#     counting main's commits read as scope creep in the review (gha#1802,
#     Morrison-Lab/lds#2196). Its own commit still counts.
cf="$tmp/bcount-stage.txt"
out=$(brun "$bfull" "$B_OWN2" "$cf" stage main)
check "stacked base (stage): main's commits excluded, own commit counted" "1" "$(cat "$cf")"
check "stacked base (stage): unreviewed commit still listed" "yes" "$(has 'subject-pr-own-2' "$out")"
check "stacked base (stage): names main's commits as already on main" "yes" "$(has "already on \`main\`" "$out")"
check "stacked base (stage): tells the reviewer to judge scope from the PR's own diff" "yes" "$(has 'judge scope from the PR' "$out")"

# 25b. MAJOR: the PR's base itself is never excluded. The PR author pushes
#     unreviewed work to a branch of their own, retargets the PR at it,
#     pushes the same commit to the PR, and retargets back; with that
#     branch as the base the commit is reachable from the base, and it must
#     still count.
( cd "$borigin" && $GIT branch stage3 feature )
( cd "$bfull" && $GIT fetch -q origin )
cf="$tmp/bcount-stage3.txt"
out=$(brun "$bfull" "$B_OWN2" "$cf" stage3 main)
check "base holding the unreviewed commit (stage3): commit still counted" "1" "$(cat "$cf")"
check "base holding the unreviewed commit (stage3): commit still listed" "yes" "$(has 'subject-pr-own-2' "$out")"
cf="$tmp/bcount-stage3-nodefault.txt"
brun "$bfull" "$B_OWN2" "$cf" stage3 >/dev/null
check "base holding the unreviewed commit, default unknown: full count" "3" "$(cat "$cf")"

# 26. SHALLOW checkout of the PR head with actions/checkout's narrow
#     refspec, main moved past the merged point. The script fetches and
#     deepens the base itself, and the base count matches the full clone's.
#     Under git 2.55 this case is what catches deepening the base by its
#     refspec: an up-to-date refspec sends no want, the base's boundary
#     never moves, and nothing is excluded (git 2.43 passes it either way).
( cd "$borigin" && $GIT update-ref refs/pull/2/head "$B_MERGED" )
bshallow="$tmp/bshallow"
mkdir -p "$bshallow"
( cd "$bshallow"
  $GIT init -q
  $GIT remote add origin "file://$borigin"
  $GIT config remote.origin.fetch '+refs/pull/2/head:refs/remotes/pull/2/head'
  $GIT fetch -q --depth=1 origin
  $GIT checkout -q --detach refs/remotes/pull/2/head
)
cf="$tmp/bcount-shallow.txt"
out=$(cd "$bshallow" && DEEPEN_STEP=1 bash "$script" "$tmp/comments-bprior.json" "$B_MERGED" "$cf" main main)
check "shallow base merge: base-branch commits not counted" "0" "$(cat "$cf")"
check "shallow base merge: base count matches the full clone (2)" "yes" "$(has "also holds 2 commit(s) already on \`main\`" "$out")"

# 27. MINOR 3: the range must not shrink. A long base merge (12 main
#     commits) with the base NOT advanced past the merged point, at a
#     DEEPEN_STEP smaller than that merge: the old code fetched the base
#     at a fixed depth after deepening, cutting the range it had deepened,
#     and the walk to the prior alone never reaches the merged commits.
lorigin="$tmp/lorigin"
mkdir -p "$lorigin"
( cd "$lorigin"
  $GIT init -q
  echo base > base.txt; $GIT add base.txt; $GIT commit -q -m "subject-base0"
  $GIT checkout -q -b feature
  echo f1 > f1.txt; $GIT add f1.txt; $GIT commit -q -m "subject-pr-own-1"
  $GIT checkout -q main
  for i in $(seq 1 12); do echo "$i" > "m$i.txt"; $GIT add "m$i.txt"; $GIT commit -q -m "subject-long-main-$i"; done
  $GIT checkout -q feature
  $GIT merge -q --no-ff main -m "Merge branch 'main' into feature"
  $GIT checkout -q main
  $GIT config uploadpack.allowReachableSHA1InWant true
  $GIT update-ref refs/pull/3/head feature
)
L_PRIOR=$( cd "$lorigin" && $GIT rev-parse feature^1 )
L_HEAD=$( cd "$lorigin" && $GIT rev-parse feature )
comments_for "$L_PRIOR" "$tmp/comments-lprior.json"
lshallow="$tmp/lshallow"
mkdir -p "$lshallow"
( cd "$lshallow"
  $GIT init -q
  $GIT remote add origin "file://$lorigin"
  $GIT config remote.origin.fetch '+refs/pull/3/head:refs/remotes/pull/3/head'
  $GIT fetch -q --depth=1 origin
  $GIT checkout -q --detach refs/remotes/pull/3/head
)
cf="$tmp/lcount-nobase.txt"
( cd "$lshallow" && DEEPEN_STEP=3 bash "$script" "$tmp/comments-lprior.json" "$L_HEAD" "$cf" ) >/dev/null
check "long base merge, shallow, no base: whole range counted (12), not cut at the prior" "12" "$(cat "$cf")"
cf="$tmp/lcount-base.txt"
out=$( cd "$lshallow" && DEEPEN_STEP=3 bash "$script" "$tmp/comments-lprior.json" "$L_HEAD" "$cf" main main )
check "long base merge, shallow: zero own commits" "0" "$(cat "$cf")"
check "long base merge, shallow: all 12 base commits counted as base" "yes" "$(has 'also holds 12 commit(s)' "$out")"
check "long base merge, shallow: history not shortened (range still 12)" "12" \
  "$(cd "$lshallow" && git rev-list --count --no-merges "$L_PRIOR..$L_HEAD")"

# 28. TEST 5: the real pull_request checkout -- refs/pull/N/merge at
#     depth 1, narrow refspec -- with an own commit after the base merge
#     and a merge that resolved a conflict by hand (MINOR 4: its file must
#     still be shown).
corigin="$tmp/corigin"
mkdir -p "$corigin"
( cd "$corigin"
  $GIT init -q
  echo base > shared.txt; $GIT add shared.txt; $GIT commit -q -m "subject-base0"
  $GIT checkout -q -b feature
  echo pr > shared.txt; $GIT add shared.txt; $GIT commit -q -m "subject-pr-own-1"
  $GIT checkout -q main
  echo main > shared.txt; $GIT add shared.txt; $GIT commit -q -m "subject-main-conflicting"
  echo m > m.txt; $GIT add m.txt; $GIT commit -q -m "subject-main-other"
  $GIT checkout -q feature
  $GIT merge -q main -m "Merge branch 'main' into feature" >/dev/null 2>&1 || true
  echo resolved-by-hand > shared.txt; $GIT add shared.txt
  $GIT commit -q -m "Merge branch 'main' into feature"
  echo f2 > f2.txt; $GIT add f2.txt; $GIT commit -q -m "subject-pr-own-2"
  # GitHub's merge ref: the PR head merged into the base tip.
  pr_head=$($GIT rev-parse feature)
  mref=$($GIT commit-tree "$($GIT rev-parse 'feature^{tree}')" -p main -p "$pr_head" -m "Merge pull request #4")
  $GIT update-ref refs/pull/4/merge "$mref"
  $GIT config uploadpack.allowReachableSHA1InWant true
)
C_PRIOR=$( cd "$corigin" && $GIT rev-parse feature~1^1 )
C_HEAD=$( cd "$corigin" && $GIT rev-parse feature )
comments_for "$C_PRIOR" "$tmp/comments-cprior.json"
cmerge="$tmp/cmerge"
mkdir -p "$cmerge"
( cd "$cmerge"
  $GIT init -q
  $GIT remote add origin "file://$corigin"
  $GIT config remote.origin.fetch '+refs/pull/4/merge:refs/remotes/pull/4/merge'
  $GIT fetch -q --depth=1 origin
  $GIT checkout -q --detach refs/remotes/pull/4/merge
)
check "merge-ref precondition: prior unreachable before the script runs" "no" \
  "$(cd "$cmerge" && git cat-file -e "$C_PRIOR" 2>/dev/null && echo yes || echo no)"
cf="$tmp/ccount.txt"
out=$(cd "$cmerge" && DEEPEN_STEP=1 bash "$script" "$tmp/comments-cprior.json" "$C_HEAD" "$cf" main main)
check "merge-ref checkout: own commit plus the hand-resolved merge count" "2" "$(cat "$cf")"
check "merge-ref checkout: lists subject-pr-own-2" "yes" "$(has 'subject-pr-own-2' "$out")"
check "merge-ref checkout: base commits excluded and named" "yes" "$(has 'also holds 2 commit(s)' "$out")"
check "merge-ref checkout: conflict-resolving merge listed with its file" "yes" \
  "$(grep -A1 "Merge branch 'main' into feature" <<<"$out" | grep -q '        shared.txt' && echo yes || echo no)"

# 29. DEEPEN_MAX reached before the base meets HEAD: fail closed to the
#     full count. main advances 20 commits past the merged point; the prior
#     and the range are reached within the cap, the base is not.
( cd "$borigin"
  $GIT checkout -q main
  for i in $(seq 1 20); do echo "$i" > "late$i.txt"; $GIT add "late$i.txt"; $GIT commit -q -m "subject-main-late-$i"; done
)
bcap="$tmp/bcap"
mkdir -p "$bcap"
( cd "$bcap"
  $GIT init -q
  $GIT remote add origin "file://$borigin"
  $GIT config remote.origin.fetch '+refs/pull/2/head:refs/remotes/pull/2/head'
  $GIT fetch -q --depth=1 origin
  $GIT checkout -q --detach refs/remotes/pull/2/head
)
cf="$tmp/bcount-cap.txt"
out=$(cd "$bcap" && DEEPEN_STEP=1 DEEPEN_MAX=4 bash "$script" "$tmp/comments-bprior.json" "$B_MERGED" "$cf" main main)
check "deepen cap before base meets HEAD: full count kept (fail closed)" "2" "$(cat "$cf")"
check "deepen cap before base meets HEAD: no base exclusion claimed" "no" "$(has 'already on' "$out")"

# 30-31. A merge whose result equals ONE parent hides from a combined diff,
#        yet is exactly the bad resolution that matters. Each origin: the
#        PR edits s, main edits s (conflicting) and k; the PR merges main.
#        The base commits are excluded, so only the merge can keep the
#        count nonzero -- at 7df594c the same range counted the main
#        commits, so a no-diff verdict tripped the gha#965 guard.
make_bad_merge() {
  # $1 = origin dir, $2 = mode: take-side | revert-base
  local dir="$1" mode="$2"
  mkdir -p "$dir"
  ( cd "$dir"
    $GIT init -q
    echo s0 > s.txt; echo k0 > k.txt; $GIT add s.txt k.txt; $GIT commit -q -m "subject-base0"
    $GIT checkout -q -b feature
    if [ "$mode" = take-side ]; then
      echo s-pr > s.txt; $GIT add s.txt
    else
      echo pr > pr.txt; $GIT add pr.txt
    fi
    $GIT commit -q -m "subject-pr-own-1"
    $GIT checkout -q main
    if [ "$mode" = take-side ]; then
      echo s-main > s.txt; $GIT add s.txt; $GIT commit -q -m "subject-main-edits-s"
    fi
    echo k-fixed > k.txt; $GIT add k.txt; $GIT commit -q -m "subject-main-fixes-k"
    $GIT checkout -q feature
    $GIT merge -q --no-commit main >/dev/null 2>&1 || true
    if [ "$mode" = take-side ]; then
      $GIT checkout -q --ours s.txt         # take the PR's side of the conflict
    else
      $GIT checkout -q HEAD -- k.txt        # revert main's k fix to the PR's copy
    fi
    $GIT add -A
    $GIT commit -q -m "Merge branch 'main' into feature"
    $GIT checkout -q main
  )
}
for mode in take-side revert-base; do
  morigin="$tmp/morigin-$mode"
  make_bad_merge "$morigin" "$mode"
  M_PRIOR=$( cd "$morigin" && $GIT rev-parse feature^1 )
  M_HEAD=$( cd "$morigin" && $GIT rev-parse feature )
  comments_for "$M_PRIOR" "$tmp/comments-m-$mode.json"
  mclone="$tmp/mclone-$mode"
  $GIT clone -q "file://$morigin" "$mclone"
  ( cd "$mclone" && $GIT checkout -q --detach "$M_HEAD" )
  if [ "$mode" = take-side ]; then want_file="s.txt"; else want_file="k.txt"; fi
  cf="$tmp/mcount-$mode.txt"
  msf="$tmp/mshas-$mode.txt"
  out=$(cd "$mclone" && bash "$script" "$tmp/comments-m-$mode.json" "$M_HEAD" "$cf" main main "$msf")
  check "$mode merge: base commits still excluded" "yes" "$(has "already on \`main\`" "$out")"
  check "$mode merge: merge kept in the unreviewed count" "1" "$(cat "$cf")"
  check "$mode merge: a flagged merge leaves the shas file empty (gha#2871)" "" "$(cat "$msf")"
  check "$mode merge: demands review" "yes" "$(has 'Mandatory review requirement:** 1 unreviewed' "$out")"
  check "$mode merge: lists $want_file under the merge" "yes" \
    "$(grep -A3 "Merge branch 'main' into feature" <<<"$out" | grep -qx "        $want_file" && echo yes || echo no)"
  check "$mode merge: never claims the range holds nothing" "no" "$(has 'holds no commit of this PR' "$out")"
done
# 31b. A flagged merge followed by a commit of the PR's own: the range has a
#      non-merge commit to list, so only the flagged-merge guard keeps the
#      shas file empty (gha#2871). Without the commit the file is empty anyway.
( cd "$tmp/mclone-take-side"
  echo after > after.txt; $GIT add after.txt; $GIT commit -q -m "subject-after-merge" )
MA_HEAD=$( cd "$tmp/mclone-take-side" && $GIT rev-parse HEAD )
macf="$tmp/mcount-after.txt"
masf="$tmp/mshas-after.txt"
( cd "$tmp/mclone-take-side" && bash "$script" "$tmp/comments-m-take-side.json" "$MA_HEAD" "$macf" main main "$masf" ) >/dev/null
check "flagged merge then own commit: count holds the merge and the commit" "2" "$(cat "$macf")"
check "flagged merge then own commit: shas file is empty (gha#2871)" "" "$(cat "$masf")"
# 31c. A clean merge of main, then a commit of the PR's own, with the base
#      given: the shas file holds only that commit, not main's commit and not
#      the merge, and its length equals the count (gha#2871). A write of
#      PRIOR..HEAD without the base exclusion would list main's commit too.
cmorigin="$tmp/cmorigin"
mkdir -p "$cmorigin"
( cd "$cmorigin"
  $GIT init -q
  echo b0 > b.txt; $GIT add b.txt; $GIT commit -q -m "subject-base0"
  $GIT checkout -q -b feature
  echo p1 > p1.txt; $GIT add p1.txt; $GIT commit -q -m "subject-pr-own-1"
  $GIT checkout -q main
  echo m1 > m1.txt; $GIT add m1.txt; $GIT commit -q -m "subject-main-1"
  $GIT checkout -q feature
  $GIT merge -q --no-ff main -m "Merge branch 'main' into feature"
  echo p2 > p2.txt; $GIT add p2.txt; $GIT commit -q -m "subject-pr-own-2"
  $GIT checkout -q main
)
S_PRIOR=$( cd "$cmorigin" && $GIT rev-parse feature~2 )
S_HEAD=$( cd "$cmorigin" && $GIT rev-parse feature )
comments_for "$S_PRIOR" "$tmp/comments-c-clean.json"
cmclone="$tmp/cmclone"
$GIT clone -q "file://$cmorigin" "$cmclone"
( cd "$cmclone" && $GIT checkout -q --detach "$S_HEAD" )
cccf="$tmp/ccount-clean.txt"
ccsf="$tmp/cshas-clean.txt"
( cd "$cmclone" && bash "$script" "$tmp/comments-c-clean.json" "$S_HEAD" "$cccf" main main "$ccsf" ) >/dev/null
check "clean main merge then own commit: count is 1" "1" "$(cat "$cccf")"
check "clean main merge then own commit: shas file holds only the own commit" "$S_HEAD" "$(cat "$ccsf")"

# 32. MINOR 2: DEEPEN_MAX reached with a shallow boundary still inside the
#     range (12 merged main commits, cap 1). Only part of the range is
#     visible: the script excludes nothing, says the range is incomplete,
#     and keeps a nonzero count even with the base given.
linc="$tmp/linc"
mkdir -p "$linc"
( cd "$linc"
  $GIT init -q
  $GIT remote add origin "file://$lorigin"
  $GIT config remote.origin.fetch '+refs/pull/3/head:refs/remotes/pull/3/head'
  $GIT fetch -q --depth=1 origin
  $GIT checkout -q --detach refs/remotes/pull/3/head
)
cf="$tmp/lcount-inc.txt"
lsf="$tmp/lshas-inc.txt"
out=$( cd "$linc" && DEEPEN_STEP=1 DEEPEN_MAX=1 bash "$script" "$tmp/comments-lprior.json" "$L_HEAD" "$cf" main main "$lsf" )
check "incomplete range at cap: count stays nonzero" "yes" "$([ "$(cat "$cf")" -ge 1 ] && echo yes || echo no)"
check "incomplete range at cap: shas file is empty, since the range is partial (gha#2871)" "" "$(cat "$lsf")"
check "incomplete range at cap: says the range is incomplete" "yes" "$(has 'Range incomplete' "$out")"
check "incomplete range at cap: excludes nothing" "no" "$(has 'already on' "$out")"

# 33. An octopus merge (main and a side branch merged into the PR at once)
#     is outside remerge-diff's reach: git 2.43 prints a warning on STDOUT
#     instead, which must not be listed as a file name, and the merge must
#     be counted by parent count, not by whatever that output holds.
oorigin="$tmp/oorigin"
mkdir -p "$oorigin"
( cd "$oorigin"
  $GIT init -q
  echo base > base.txt; $GIT add base.txt; $GIT commit -q -m "subject-base0"
  $GIT checkout -q -b feature
  echo f1 > f1.txt; $GIT add f1.txt; $GIT commit -q -m "subject-pr-own-1"
  $GIT checkout -q -b side main
  echo s1 > s1.txt; $GIT add s1.txt; $GIT commit -q -m "subject-side-1"
  $GIT checkout -q main
  echo m1 > m1.txt; $GIT add m1.txt; $GIT commit -q -m "subject-main-1"
  $GIT checkout -q feature
  $GIT merge -q --no-ff main side -m "Octopus merge of main and side"
  $GIT checkout -q main
)
O_PRIOR=$( cd "$oorigin" && $GIT rev-parse feature^1 )
O_HEAD=$( cd "$oorigin" && $GIT rev-parse feature )
check "octopus precondition: the merge has three parents" "4" \
  "$(cd "$oorigin" && git rev-list --parents -n1 "$O_HEAD" | wc -w | tr -d ' ')"
comments_for "$O_PRIOR" "$tmp/comments-o.json"
oclone="$tmp/oclone"
$GIT clone -q "file://$oorigin" "$oclone"
( cd "$oclone" && $GIT checkout -q --detach "$O_HEAD" )
cf="$tmp/ocount.txt"
out=$(cd "$oclone" && bash "$script" "$tmp/comments-o.json" "$O_HEAD" "$cf" main main)
check "octopus merge: counted with the side commit (1 + 1)" "2" "$(cat "$cf")"
check "octopus merge: listed with the octopus note" "yes" \
  "$(has '(octopus merge: re-merge not supported; examine by hand; counted)' "$out")"
check "octopus merge: no git warning listed as a file" "no" "$(has 'warning' "$out")"

# 34. A range holding ONLY a merge, no non-merge commit (gha#1011 review):
#     HEAD = commit-tree of PRIOR's tree plus secret.txt, parents PRIOR and
#     a main commit that is already an ancestor of PRIOR. git merge refuses
#     this ("Already up to date"); anyone with push access can build it.
#     `rev-list --no-merges PRIOR..HEAD` is empty, so an early exit on that
#     count skipped the re-merge check and reported nothing with count 0.
#     The merge must count in every path: default-branch base, no base, and
#     a non-default base.
sorigin="$tmp/sorigin"
mkdir -p "$sorigin"
( cd "$sorigin"
  $GIT init -q
  echo base > base.txt; $GIT add base.txt; $GIT commit -q -m "subject-base0"
  echo m1 > m1.txt; $GIT add m1.txt; $GIT commit -q -m "subject-main-1"
  $GIT checkout -q -b feature
  echo f1 > f1.txt; $GIT add f1.txt; $GIT commit -q -m "subject-pr-own-1"
  $GIT branch stage2 feature
  prior=$($GIT rev-parse HEAD)
  main_tip=$($GIT rev-parse main)
  $GIT merge-base --is-ancestor "$main_tip" "$prior"
  echo "secret" > secret.txt
  $GIT add secret.txt
  tree=$($GIT write-tree)
  sneaky=$($GIT commit-tree "$tree" -p "$prior" -p "$main_tip" -m "Merge branch 'main' into feature")
  $GIT reset -q --hard "$prior"
  $GIT update-ref refs/heads/feature "$sneaky"
  $GIT checkout -q main
)
S_PRIOR=$( cd "$sorigin" && $GIT rev-parse feature^1 )
S_HEAD=$( cd "$sorigin" && $GIT rev-parse feature )
check "merge-only precondition: no non-merge commit in range" "0" \
  "$(cd "$sorigin" && git rev-list --count --no-merges "$S_PRIOR..$S_HEAD")"
check "merge-only precondition: remerge-diff names secret.txt" "secret.txt" \
  "$(cd "$sorigin" && git show --remerge-diff --format= --name-only "$S_HEAD" | sed '/^$/d')"
comments_for "$S_PRIOR" "$tmp/comments-s.json"
sclone="$tmp/sclone"
$GIT clone -q "file://$sorigin" "$sclone"
( cd "$sclone" && $GIT checkout -q --detach "$S_HEAD" )
for variant in default-base no-base non-default-base; do
  case "$variant" in
    default-base)     args=(main main) ;;
    no-base)          args=() ;;
    non-default-base) args=(stage2 main) ;;
  esac
  cf="$tmp/scount-$variant.txt"
  rm -f "$cf"
  out=$(cd "$sclone" && bash "$script" "$tmp/comments-s.json" "$S_HEAD" "$cf" ${args[@]+"${args[@]}"})
  check "merge-only range ($variant): merge counted" "1" "$(cat "$cf")"
  check "merge-only range ($variant): secret.txt listed under the merge" "yes" \
    "$(grep -A2 "Merge branch 'main' into feature" <<<"$out" | grep -qx '        secret.txt' && echo yes || echo no)"
  check "merge-only range ($variant): demands review" "yes" "$(has 'Mandatory review requirement:** 1 unreviewed' "$out")"
done

if [ "$failures" -gt 0 ]; then
  echo "::error::$failures compute-incremental-range case(s) failed" >&2
  exit 1
fi
echo "All compute-incremental-range cases passed."
