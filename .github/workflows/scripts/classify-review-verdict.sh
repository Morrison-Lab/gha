#!/usr/bin/env bash
# Classifies a Claude Code Review assistant verdict text as clean vs not clean.
#
# Usage: classify-review-verdict.sh <review-text-file> [unreviewed-commits] [head-sha]
#
# A fourth argument, --unfenced-rerun, is internal: the script passes it to
# its own gha#1021 re-run and no caller should.
#
# Reads the extracted review assistant text (from check-review-execution.sh or
# review.txt in the review payload artifact) and outputs:
#   clean=true|false
#   verdict=<slug>
# to $GITHUB_OUTPUT (if set) and stdout.
#
# A verdict is clean (clean=true) when the verdict section states an
# affirmative clean conclusion ("Ready for merge", "Clean", "Approved",
# "No findings") and does NOT state an unnegated rejection or blocking status
# ("Needs more work", "Changes requested", "Blocked", "Impasse", "Rejected").
#
# A well-formed structured "review-data" payload (an HTML comment carrying a
# schema_version and a verdict of CLEAN or NOT_CLEAN) is classified from that
# field directly and takes precedence over the prose scan (gha#845). Any
# other body -- no such payload, malformed JSON, or a verdict value outside
# CLEAN/NOT_CLEAN -- falls back to the prose scan unchanged.
#
# A clean answer from either route is still held back when findings from an
# earlier round are open: see _has_unsettled_prior_findings().
#
# Offline tests live in tests/run-classify-review-verdict-tests.sh.
set -euo pipefail

REVIEW_FILE="${1:?usage: classify-review-verdict.sh <review-text-file> [unreviewed-commits] [head-sha]}"
GITHUB_OUTPUT="${GITHUB_OUTPUT:-/dev/null}"
UNREVIEWED_COMMITS="${2:-${UNREVIEWED_COMMITS:-0}}"
HEAD_SHA="${3:-${HEAD_SHA:-}}"

CLASSIFY_SELF="${BASH_SOURCE[0]}" \
  python3 - "$REVIEW_FILE" "$GITHUB_OUTPUT" "$UNREVIEWED_COMMITS" "$HEAD_SHA" "${4:-}" << 'EOF'
import json
import os
import re
import sys

review_file = sys.argv[1]
output_file = sys.argv[2]
unreviewed_commits_str = sys.argv[3] if len(sys.argv) > 3 else (os.environ.get("UNREVIEWED_COMMITS") or "0")
head_sha_param = sys.argv[4] if len(sys.argv) > 4 else (os.environ.get("HEAD_SHA") or "")
# Set only on the gha#1021 re-run below; see unclosed_fence_rerun().
# Set only by unclosed_fence_rerun() for its own child, through argv rather
# than the environment, so a variable left in a caller's environment cannot
# put an ordinary run into child mode.
_UNFENCED_RERUN = len(sys.argv) > 5 and sys.argv[5] == "--unfenced-rerun"
try:
    unreviewed_commits = int(unreviewed_commits_str)
except Exception:
    unreviewed_commits = 0

text = ""
payload = None

_DETERMINER_WORDS = r"a|an|the|this|that|any|such|every|each"
_NOUN_WORDS = (
    r"claim|claims|bug|bugs|issue|issues|hazard|hazards|case|cases|"
    r"check|checks|guard|guards|pattern|patterns|rule|rules|logic|"
    r"detection|handling|reproduction|finding|findings|observation|observations|"
    r"skip|skips|phrase|phrases|trigger|triggers|heuristic|heuristics|behavior|"
    r"scenario|scenarios|discussion|discussions"
)

_CORE_PATTERNS = (
    r"verdict\b[: \t*_#-]*\bskipped|"
    r"no\s+new\s+diff|"
    r"no\s+new\s+content\s+(?:exists|versus|since|in\s+this\s+pr)|"
    r"no\s+new\s+commits|"
    r"(?P<nocode>no\s+code\s+(?:has\s+)?changed)|"
    r"no\s+substantive\s+(?:logic\s+)?changes|"
    r"head\s+has\s+not\s+moved|"
    r"unchanged\s+head|"
    r"all\s+(?:content|changes|code).*(?:already\s+reviewed|reviewed\s+in\s+(?:the\s+)?(?:prior|previous)\s+round)|"
    r"already\s+reviewed\s+in\s+(?:the\s+)?(?:prior|previous)\s+round(?!\s+(?:is|was|are|were)?\s*not\b)|"
    r"no\s+commits\s+have\s+landed(?!\s+(?:and\s+stops|(?:since\s+[^\n.,;]+?\s+)?that\s+were\s+(?:skipped|missed|unreviewed)\b))|"
    r"reaffirmed.*no\s+new\s+findings"
)

_NO_DIFF_CANDIDATE_RE = re.compile(
    rf"(?i)\b(?:(?P<determiner>{_DETERMINER_WORDS})\s+)?(?:{_CORE_PATTERNS})(?:\s+(?P<noun>{_NOUN_WORDS}))?\b"
)

def strip_quoted_strings(src_lines):
    out = []
    for line in src_lines:
        l = expand_contractions(line)
        l = re.sub(r"\b[A-Za-z0-9_]+['’](?:s|d|ll|m|re|ve)\b", " ", l)
        l = re.sub(r'"[^"\n]*"', " ", l)
        l = re.sub(r'“[^”\n]*”', " ", l)
        l = re.sub(r'‘[^’\n]*’', " ", l)
        l = re.sub(r"(?<!\w)'[^'\n]*'(?!\w)", " ", l)
        out.append(l)
    return out

_VERDICT_HEADING_RE = re.compile(r'^[ \t]*#{1,6}[ \t]+(\*\*)?verdict\b', re.IGNORECASE)

# gha#2871: on Morrison-Lab/lds#4310 a review of one comment-only commit said
# "I did not rerun the tests, because no code changed" beside "this commit
# changes only a comment", and its payload named the head. "No code changed"
# there describes the commit it read, not an empty range.
# Whether a sentence describes the commit cannot be decided from its wording:
# a regex over the text let a description of any commit, a negated one, or a
# "comment-stripping function" excuse it. So the reviewer states the answer in
# the review-data payload, as for prior_findings (gha#2528), and git checks it:
# only a payload that sets new_commits to NON_CODE and lists, in
# new_commits_read, exactly the unreviewed commits that
# compute-incremental-range.sh computed (UNREVIEWED_SHAS, one listed sha per
# commit) sets that one pattern aside. That range is empty whenever it could
# not be computed exactly (no boundary, a force-push, a shallow range, a merge
# unlike git's own), so the excuse never holds there. What the commits change
# stays the reviewer's claim; the gate checks only that it names them all.
# Every other no-diff pattern, and "no code changed" in any other review,
# still fails closed.
_SHA_RE = re.compile(r"[0-9a-f]{7,40}")
_FULL_SHA_RE = re.compile(r"[0-9a-f]{40}")


def _computed_range():
    shas = (os.environ.get("UNREVIEWED_SHAS") or "").lower().split()
    if not shas or not all(_FULL_SHA_RE.fullmatch(s) for s in shas):
        return []
    if len(shas) != unreviewed_commits:
        return []
    return shas


def _payload_declares_non_code_range():
    if not isinstance(payload, dict) or "schema_version" not in payload:
        return False
    declared = payload.get("new_commits")
    if not isinstance(declared, str) or declared.strip().upper() != "NON_CODE":
        return False
    read = payload.get("new_commits_read")
    if not isinstance(read, list) or not all(isinstance(s, str) for s in read):
        return False
    listed = [s.strip().lower() for s in read]
    if not all(_SHA_RE.fullmatch(s) for s in listed):
        return False
    computed = _computed_range()
    if not computed:
        return False
    # Each computed commit is named by exactly one listed sha and each listed
    # sha names exactly one computed commit, so the two lists match one to one:
    # a sha listed twice (even at two lengths), one naming no unreviewed
    # commit, a prefix shared by two, or a commit left out each fails.
    return all(sum(c.startswith(s) for s in listed) == 1 for c in computed) and all(
        sum(c.startswith(s) for c in computed) == 1 for s in listed
    )


def _has_no_diff_claim(non_code_range=False):
    if not text:
        return False
    # Strip fences, blockquotes, HTML comments, code spans, and quoted strings
    # so quoted diffs, prompt instructions, or code discussions (in backticks,
    # single quotes, double quotes, or curly quotes) are never treated as
    # review claims (gha#965).
    stripped_lines = strip_machine_payloads(strip_quoted_strings(strip_code_spans(text.splitlines())))
    # Scope to the verdict section if present so code review discussions of the
    # PR's changes or bug fixes cannot be misread as verdict statements (gha#965).
    last_idx = -1
    for i, line in enumerate(stripped_lines):
        if _VERDICT_HEADING_RE.search(line):
            last_idx = i
    target_lines = stripped_lines[last_idx:] if last_idx != -1 else stripped_lines
    stripped = "\n".join(target_lines)
    for m in _NO_DIFF_CANDIDATE_RE.finditer(stripped):
        if m.group("determiner") or m.group("noun"):
            continue
        if m.group("nocode") and non_code_range:
            continue
        return True
    return False

# gha#2270: a round that leaves an earlier round's findings unsettled is not
# clean. On Morrison-Lab/lds#3507 a one-commit round wrote "I did not recheck
# them against the current head ... they remain for the author to settle" and
# "Whether the earlier findings are still open is not settled by this review.",
# then gave the verdict CLEAN, and require-clean-verdict passed. The prompt now
# asks each round to mark every earlier finding fixed, rebutted, or still open;
# this guard fails closed when the review's own words say it did not.
# Matched over the whole review, outside quotes, code, fences, and blockquotes,
# because the admission sat in the body as well as under the verdict.
_PRIOR = r"(?:earlier|prior|previous|last\s+round(?:['’]s)?|open)"
# Nouns a review re-checks that are not earlier findings.
_NOT_FINDINGS = (
    r"(?:lines?|files?|hunks?|macros?|definitions?|parts?|sections?|commits?|"
    r"changes?|pages?|steps?|cases?|tests?|paths?|links?|cells?|chunks?|blocks?)\b"
)
_UNSETTLED_PRIOR_RE = re.compile(
    r"(?i)(?<!\bno\s)(?<!\bnone\sof\s)(?<!\bnone\sof\sthe\s)(?:"
    # "not settled by this review", "is not settled in this round"
    r"\bnot\s+(?:been\s+)?settled\s+(?:by|in)\s+this\s+(?:review|round)\b|"
    # "did not re-verify the earlier findings", "did not recheck those two findings"
    r"\b(?:did|have|has|could)\s+not\s+re-?(?:check|checked|verify|verified|review|reviewed|read|examine|examined|evaluate|evaluated)\s+"
    rf"(?:(?:those|these)\s+(?:(?:\d+|two|three|four|five|still|other|remaining|blocking|{_PRIOR})\s+){{0,3}}findings?|(?:the\s+)?{_PRIOR}\s+findings?)\b|"
    # "they remain for the author to settle"
    r"\bremains?\s+for\s+the\s+(?:author|maintainer|reviewer)s?\s+to\s+(?:settle|resolve|verify|confirm|check)\b|"
    # "the earlier findings remain unsettled / unverified / unchecked"
    rf"\b{_PRIOR}\s+findings?\s+(?:remains?|are\s+still|is\s+still|stay|stays)\s+"
    r"(?:unsettled|unverified|unchecked|unconfirmed|undetermined|unknown)\b|"
    # a sentence opening "Whether the earlier findings are ...": the clause as
    # subject that reports a question open instead of answering it. The open
    # predicate must follow in the same clause, so a sentence that answers
    # ("Whether the earlier findings are fixed: yes, all three.") passes.
    rf"(?:^[ \t>*_-]*|[.!?:][*_)]*\s+)whether\s+(?:the\s+|any\s+of\s+the\s+)?{_PRIOR}\s+findings?\s"
    r"[^,:;.!?\n]*?\b(?:is|are|was|were|remains?)\s+(?:still\s+|yet\s+)?"
    r"(?:not\s+(?:yet\s+)?(?:settled|known|clear|decided|determined|resolved|verified|checked)"
    r"|unsettled|unclear|unknown|undecided|unresolved|unverified|unchecked|open|an\s+open\s+question)\b"
    # ...and not answered at once: "Whether the earlier findings are still
    # open: no, all three are fixed." passes.
    r"(?!\s*[:?])"
    r")",
    re.MULTILINE,
)


# "did not re-check those" may mean the findings or anything else, so it counts
# only when the review declares nothing (_declared_prior_findings) or its
# sentence has already named the findings (_recheck_names_findings). "those" or
# "these" before another noun names that thing, not the findings: "I did not
# re-check those lines" (Morrison-Lab/csci201#164).
_RECHECK_THOSE_RE = re.compile(
    r"(?i)\b(?:did|have|has|could)\s+not\s+re-?(?:check|checked|verify|verified|review|reviewed|read|examine|examined|evaluate|evaluated)\s+"
    rf"(?:those|these)\b(?!\s+{_NOT_FINDINGS})"
)
# "did not re-read them" is an unsettled finding unless the same sentence
# names something else for "them" to mean, such as the PR description and the
# issue (Morrison-Lab/qwx#7). The default stays fail-closed: a "them" with no
# such antecedent in its own sentence, "The earlier findings are open. I did
# not re-check them.", still counts.
_RECHECK_THEM_RE = re.compile(
    r"(?i)\b(?:did|have|has|could)\s+not\s+re-?(?:check|checked|verify|verified|review|reviewed|read|examine|examined|evaluate|evaluated)\s+them\b"
)
_OTHER_ANTECEDENT_RE = re.compile(
    r"(?i)\b(?:descriptions?|pr\s+bod(?:y|ies)|pull\s+request\s+bod(?:y|ies))\b"
)


_FINDINGS_RE = re.compile(r"(?i)\bfindings?\b")


def _sentence_before(joined, end):
    return joined[max(joined.rfind(c, 0, end) for c in ".!?\n") + 1:end]


def _recheck_names_findings(joined):
    """Whether a "did not re-check them / those" follows "finding(s)" in its sentence."""
    return any(
        _FINDINGS_RE.search(_sentence_before(joined, m.start()))
        for regex in (_RECHECK_THEM_RE, _RECHECK_THOSE_RE)
        for m in regex.finditer(joined)
    )


def _recheck_them_is_unsettled(joined):
    for m in _RECHECK_THEM_RE.finditer(joined):
        before = _sentence_before(joined, m.start())
        if _FINDINGS_RE.search(before) or not _OTHER_ANTECEDENT_RE.search(before):
            return True
    return False


def _declared_prior_findings():
    """The review-data payload's prior_findings value, or None when it has none.

    What "them" means in "I did not re-check them" cannot be decided from the
    wording: clean reviews were failed over link targets, definitions, and issue
    states (gha#2319, gha#2374, gha#2528), and each narrower wording rule passed
    some real admission. So the reviewer states the answer in the payload.

    A later verdict heading supersedes the payload, so only its UNSETTLED still
    counts then: that can hold a review back but never clear one.
    """
    source = payload if payload is not None else superseded_payload
    if not isinstance(source, dict) or "schema_version" not in source:
        return None
    declared = source.get("prior_findings")
    declared = declared.strip().upper() if isinstance(declared, str) else ""
    allowed = ("NONE", "SETTLED", "UNSETTLED") if payload is not None else ("UNSETTLED",)
    return declared if declared in allowed else None


def _has_unsettled_prior_findings():
    if not text:
        return False
    declared = _declared_prior_findings()
    if declared == "UNSETTLED":
        return True
    stripped_lines = strip_machine_payloads(strip_quoted_strings(strip_code_spans(text.splitlines())))
    joined = "\n".join(stripped_lines)
    # A sentence that names the findings counts whatever the payload declares.
    if _UNSETTLED_PRIOR_RE.search(joined):
        return True
    if declared is not None:
        # Rejoin wrapped lines, so a sentence that breaks after "findings" still names them.
        return _recheck_names_findings(re.sub(r"\n(?![ \t]*(?:\n|[-*+#]|\d+[.)]))", " ", joined))
    return bool(_RECHECK_THOSE_RE.search(joined)) or _recheck_them_is_unsettled(joined)


def record(clean, slug):
    if clean == "true" and _has_unsettled_prior_findings():
        clean, slug = "false", "unsettled-prior-findings"
    if unreviewed_commits > 0:
        if slug == "skipped":
            clean, slug = "false", "unreviewed-commits-skipped"
        elif clean == "true":
            # 1. Structural check: compare claimed reviewed commit against head_sha if available
            claimed_commit = None
            if isinstance(payload, dict):
                c = payload.get("commit_sha")
                if isinstance(c, str) and re.match(r'^[0-9a-fA-F]{7,40}$', c.strip()):
                    claimed_commit = c.strip()
            if not claimed_commit and text:
                m = list(re.finditer(r'(?i)\bReviewed commit:\s*([0-9a-fA-F]{7,40})\b', text))
                if m:
                    claimed_commit = m[-1].group(1)

            head_clean = head_sha_param.strip()
            if head_clean and claimed_commit and not (head_clean.lower().startswith(claimed_commit.lower()) or claimed_commit.lower().startswith(head_clean.lower())):
                # If claimed commit does not match head, fail closed to unreviewed-commits-skipped.
                clean, slug = "false", "unreviewed-commits-skipped"
            elif _has_no_diff_claim(non_code_range=_payload_declares_non_code_range()):
                # Even if claimed commit matches head_clean (or head_sha/claimed_commit is missing),
                # fail closed if the verdict section explicitly claims no new diff while unreviewed commits exist (gha#965).
                clean, slug = "false", "unreviewed-commits-skipped"
    # gha#1021: on the re-run over a review whose trailing fence was unclosed,
    # a clean verdict needs the review's own payload to name the head commit
    # in full, since that text is otherwise rendered as a code block.
    if _UNFENCED_RERUN and clean == "true" and not _payload_names_head():
        clean, slug = "false", "no-verdict"
    _emit(clean, slug)

def _emit(clean, slug):
    if output_file and output_file != "/dev/null" and os.path.exists(output_file):
        with open(output_file, "a", encoding="utf-8") as f:
            f.write(f"clean={clean}\nverdict={slug}\n")
    print(f"clean={clean}\nverdict={slug}")
    sys.exit(0)

if not os.path.isfile(review_file):
    record("false", "missing-file")

try:
    with open(review_file, "r", encoding="utf-8", errors="replace") as f:
        # NUL bytes are replaced with a SPACE here, before anything downstream
        # can rely on their absence (gha#827 review).
        #
        # strip_emphasis protects an intra-word underscore by swapping it for a
        # NUL sentinel and swapping it back afterwards. That final replace
        # cannot tell its own sentinel from a NUL that was already in the text,
        # so a real one became an underscore, merged two words into a single
        # \w-class token, and stopped a genuine rejection phrase from matching:
        # "needs<NUL>more work" after the verdict heading scored
        # ready-for-merge instead of needs-more-work. That is the false-CLEAN
        # direction, which bypasses require-clean-verdict on a review that said
        # the opposite.
        #
        # An earlier revision of the sentinel comment asserted NUL was "stripped
        # from the review text by the time it reaches here". That was never
        # checked and is false: check-review-execution.sh extracts the text with
        # `jq -r`, which passes a NUL straight through, and errors="replace"
        # does not touch it either, since NUL is a valid single-byte UTF-8
        # codepoint rather than an invalid sequence. Verified:
        #   python3 -c "import json; print(json.dumps({'a':'foo\x00bar'}))" \
        #     | jq -r '.a' | od -c   ->   f o o \0 b a r
        #
        # A SPACE rather than deletion, for the reason the placeholder above is
        # a word rather than nothing: deleting glues the neighbours together
        # ("needs<NUL>more" -> "needsmore") and reproduces the same class of
        # missed match it is meant to fix.
        text = f.read().replace("\x00", " ")
except Exception:
    record("false", "missing-file")

if not text.strip():
    record("false", "no-output")

# --- Shared fence/blockquote region tracking (gha#845 review, finding 1) ---
#
# Both the review-data payload extraction below and strip_machine_payloads
# (further down) need to know whether a given line sits inside an open
# fenced code block. Keeping that state machine in exactly one place is what
# makes the two agree -- a payload only strip_machine_payloads considered
# fenced, while the payload scan above it did not (or vice versa), is
# exactly how a blockquoted or fenced stale/adversarial payload got trusted
# as the live verdict: a review whose prose verdict was "Needs more work"
# and which blockquoted (or fenced) an older CLEAN payload was classified
# clean=true, because the payload scan searched the raw, unstripped text.
# CommonMark only recognizes a fence indented 0-3 spaces; 4+ spaces or a tab
# is an INDENTED code block instead, a distinct construct these two regexes
# used to ignore entirely. That is a payload-trust gap rather than a
# rendering nuance here (gha#845 second review, finding 3): a
# `<!-- review-data: ... -->` line sitting inside a tab- or 4-space-indented
# fence was tracked as neither fenced nor blockquoted, so the payload scan
# below trusted it as the live verdict even while the prose verdict said
# otherwise. The fix widens both patterns to ALSO recognize a fence marker
# preceded by a tab or by any number of spaces (not only 0-3), so a deeply
# indented ``` fence is tracked the same as a top-level one. That is
# deliberately broader than CommonMark's own rule -- erring toward treating
# more content as fenced only ever REMOVES trust from a payload, never adds
# it, which is the safe direction for a fast path whose whole point is
# deciding what to trust.
_FENCE_OPEN_RE = re.compile(r'[ \t]*(`{3,}|~{3,})')
_FENCE_CLOSE_RE = re.compile(r'[ \t]*(`{3,}|~{3,})[ \t]*$')
_BLOCKQUOTE_RE = re.compile(r'[ \t]*>')
# A line indented by a tab or 4+ spaces is CommonMark's plain indented code
# block, with no fence markers at all -- so a `<!-- review-data: ... -->`
# line indented that way was previously tracked as ordinary unfenced,
# unquoted text and trusted like any other line. Simplest fix (gha#845
# second review, finding 3): exclude such a line from the payload candidate
# text outright, rather than modeling list-continuation indentation, which
# this scan has no other reason to understand.
_INDENTED_RE = re.compile(r'^(?:\t| {4,})')

# gha#850 made the posted review text able to carry a LATER complete block
# after the one the payload belongs to: an appended self-correction is kept
# alongside the review it corrects, so both reach this scan. A payload states
# the verdict of the block it sits in, and the last-match-wins rule above picks
# the last MARKER rather than the last STATEMENT -- so a retracting correction,
# which carries no payload of its own, lost to the CLEAN payload of the review
# it retracted, and require-clean-verdict went green on a verdict the reviewer
# had explicitly withdrawn (gha#857 review, finding 1).
#
# The supersession signal is an authored verdict HEADING after the last payload
# marker, close to what check-review-execution.sh's span rule treats as a
# complete later block. The two agree on the anchor, the hash run, and the
# absence of leading emphasis; they differ on purpose past the word, since that
# rule only has to decide which blocks are candidates while this one has to
# decide whether a statement supersedes, so `### Verdict rationale` is an
# authored heading there and not a supersession here.
#
# Production places the payload immediately after its own `### Verdict`
# section (run-claude-review-attempt/action.yml); that
# constrains where the payload goes rather than forbidding anything after it,
# so the signal is chosen for fitting the shape rather than being unreachable
# by any other. A single uncorrected review CAN write a heading after its
# payload, which is why the regex below matches a verdict heading proper and
# not any heading beginning with the word.
#
# The LABEL forms (`Verdict:`, `**Verdict**`) the prose scan also accepts are
# checked separately below for polarity contradiction (gha#863). gha#710's follow-up
# tail is written that way and often means "my verdict stands unchanged", so
# confirming tails remain on the payload fast path without standing it down.
# When a label tail genuinely contradicts the payload's polarity, the fast path
# stands down so the prose scan decides.
#
# Matched against _payload_candidate_text, not the raw body, so a heading that
# is fenced, blockquoted or indented cannot fake a retraction -- the same
# exclusion the marker search itself relies on.
#
# The heading must be a verdict heading PROPER -- the word, then a separator or
# the end of the line -- rather than any heading whose text starts with it. A
# \b-terminated prefix also matched `### Verdict rationale` and
# `### Verdict summary`, which are ordinary sections of a single uncorrected
# review, so writing one discarded that review's payload and re-scored it from
# prose: exactly the gha#811 failure the fast path was added to prevent
# (gha#857 review round 2, finding 1, which reproduced all three spellings
# flipping an approving review to `impasse`).
#
# A separator counts, because a status written on the heading line
# (`### Verdict: Needs more work`) is a form this file handles deliberately in
# its own prose scan and pins twice in its suite. Requiring end-of-line alone
# let that spelling through unsuperseded, which is not a safe way to be wrong:
# for a RETRACTION the pre-gha#857 behaviour is the false CLEAN this rule
# exists to stop (round 3, finding 1).
#
# No leading emphasis, and the same `^ {0,3}` anchor the jq sibling uses, so
# the two detectors agree on what a heading is. `### **Verdict:**` matching
# here while `authored_heading` rejected it meant a block the span rule reads
# as a gha#710 tail -- whose meaning is confirmation -- was read here as a
# fresh complete one, inverting it and reddening an approving review; and a
# line indented two spaces then a tab sits at column 4, which is indented code
# to CommonMark and to the jq, but satisfied neither `_INDENTED_RE` nor a
# `^[ \t]*` anchor (round 3, findings 2 and 5). Production mandates the exact
# form, "a level-3 heading whose text is exactly `Verdict`"
# (run-claude-review-attempt/action.yml), so this is also the form a
# template-following correction writes.
#
# What disqualifies a heading is stated as what may NOT follow the word rather
# than as a list of separators that may. Enumerating separators went wrong
# twice, in opposite directions. Admitting a bare dash matched the hyphenated
# WORD in `### Verdict-bearing span rule`, and "verdict-bearing" is vocabulary
# this repo writes constantly, so a review OF this repo was the likeliest
# producer (round 4, finding 1). Requiring whitespace before one then excluded
# `### Verdict (revised)`, `### Verdict, revised` and an unspaced em dash, each
# of which leaves the stale payload deciding (round 5, finding 2).
#
# `(?![ \t]*-?\w)` says the one thing that actually distinguishes them: a
# heading whose word CONTINUES -- into a following word, or through a hyphen
# JOINED to one -- is a section title, and anything else is a verdict heading
# with or without a qualifier. What settles a dash is whether a word follows it
# immediately, not whether a space precedes it: ` - needs more work` is a
# separator, while both `-bearing` and ` -bearing` are continuations. An
# earlier revision keyed on the preceding space instead, and so read
# ` -bearing` as a separator (round 6, finding 4).
#
# Out: `### Verdict rationale`, `### Verdict summary`, `### Verdict-bearing`,
# `### Verdicts`.
# In: `### Verdict`, `### Verdict:`, `### Verdict: Needs more work`,
# `### Verdict (revised)`, `### Verdict, revised`, and both dash spellings.
#
# No end-of-line alternative is needed, and with it goes the question of a
# trailing carriage return, which could not arrive anyway:
# _payload_candidate_text is rebuilt from text.splitlines(), which consumes a
# CRLF pair whole.
_SUPERSEDING_HEADING_RE = re.compile(
    r'^ {0,3}#{1,6}[ \t]+verdict(?![ \t]*-?\w)',
    re.IGNORECASE | re.MULTILINE,
)

# gha#863: a candidate verdict line in label form (`Verdict:`, `**Verdict:**`)
# that can contradict an earlier payload if its polarity disagrees.
# Deliberately excludes markdown headings (`#{1,6}`), which are handled above by
# `_SUPERSEDING_HEADING_RE` (where `### **Verdict:**` is deliberately rejected as
# a superseding heading per gha#857 review round 3, finding 2).
# Uses the same `(?![ \t]*-?\w)` exclusion so section titles (`Verdict rationale`,
# `Verdict summary`, `Verdict-bearing`) are never treated as verdict tails.
_SUPERSEDING_LABEL_RE = re.compile(
    r'^ {0,3}(?:[>*_#-]*\bverdict\b(?![ \t]*-?\w))',
    re.IGNORECASE | re.MULTILINE,
)


def _open_fence(line):
    """Return (char, length) if `line` opens a new fenced code block, else None."""
    m = _FENCE_OPEN_RE.match(line)
    if not m:
        return None
    return m.group(1)[0], len(m.group(1))


def _fence_closes(line, fence_char, fence_len):
    """Whether `line` closes a fence opened with `fence_char`/`fence_len`.

    A fence closes only on a run of the same character at least as long as
    the opener with nothing but whitespace after it (matching
    strip-non-invoking-markup.sh's rule, and CommonMark's).
    """
    m = _FENCE_CLOSE_RE.match(line)
    return bool(m and m.group(1)[0] == fence_char and len(m.group(1)) >= fence_len)


def _iter_fence_and_quote_state(lines):
    """Yield (line, in_fence, quoted) for each source line.

    in_fence tracks the SAME top-level fence state strip_machine_payloads
    uses below, via the shared _open_fence/_fence_closes helpers, so the two
    cannot disagree about what is fenced. quoted is True only for a
    non-fenced blockquote line (a leading '>' after optional whitespace);
    CommonMark does not treat a '>' inside a fence as a blockquote marker,
    so quoted is never reported while in_fence is True.
    """
    fence_char = ""
    fence_len = 0
    for raw in lines:
        line = raw
        if fence_char:
            if _fence_closes(line, fence_char, fence_len):
                fence_char = ""
                fence_len = 0
            yield line, True, False
            continue
        opened = _open_fence(line)
        if opened:
            fence_char, fence_len = opened
            yield line, True, False
            continue
        yield line, False, bool(_BLOCKQUOTE_RE.match(line))



# Machine payloads and quoted blocks are not verdict statements (gha#819).
# This repo's reviews emit a structured review-data block AFTER the verdict
# heading -- once as an HTML comment, once in a ```json fence -- and the scan
# below is last-match-wins, so one finding word in that JSON prose overrode
# the stated verdict. Measured on gha#811: `"holistic_assessment": "The
# gh-pages concurrency-deadlock audit ..."` scored an approving review
# `impasse`, and require-clean-verdict failed the job on it. A PR whose
# SUBJECT is a blocked or deadlocked condition cannot avoid that by
# rewording, which is why these regions are excluded structurally rather than
# the keyword list being narrowed.
#
# EVERY fenced block is excluded, not only the two payload spellings this
# repo emits, and the stripping covers the whole document rather than just
# the part after the heading -- which is what stops a fenced heading from
# winning last_idx below. That is deliberate and it cuts both ways: a
# reviewer who states an approving verdict and then puts a genuinely blocking
# note inside a fence is scored clean. The alternative -- matching on
# `<!-- review-data:` and ```json specifically -- would classify from any
# other fenced content, which is how a review that merely QUOTES a verdict
# block (as a review of this very change does) scores from the quotation.
# Quoted text is the commoner shape by far, so it is the one worth being
# wrong about.
#
# Stripping happens BEFORE the verdict-heading scan, not after it. Scanning
# first lets a heading inside a fence win `last_idx`, and classification then
# starts mid-payload (gha#819 review, finding 1).
#
# Comment SPANS are excised rather than whole lines, so `**Ready for merge.**
# <!-- run 123 -->` keeps its verdict; dropping the line lost it (finding 2).
# The scan repeats within a line, so a second opener after a closed span is
# still seen (finding 3).
#
# Fence tracking takes its closing rule from strip-non-invoking-markup.sh: a
# fence closes only on a run of the same character at least as long as the
# opener with nothing but whitespace after it, and an unclosed fence runs to
# the end of the text. A fence marker preceded by any run of spaces or a tab
# is recognized, and a line indented by a tab or four or more spaces with no
# fence at all (CommonMark's indented code block) is excluded from the payload
# scan directly; what is still not modelled is a fence nested inside a list
# item's own indentation being treated as part of that item (round 2, finding
# 4, and the gha#845 fourth review).
#
# Blockquoted lines are blanked too, not only fenced ones (gha#845 third
# review, finding 1). The heading comment above already claims "quoted
# blocks are not verdict statements", but until now that claim only held for
# fenced quoting -- a line starting with `>` (optional leading whitespace)
# fell through this loop unstripped, so a quoted `### Verdict` heading or a
# quoted keyword could still win the heading/prose scan below. The
# review-data payload scan above already blanks blockquoted lines for the
# same reason (gha#845 review, finding 1) and tracks blockquote state with
# _BLOCKQUOTE_RE via _iter_fence_and_quote_state; this reuses the same
# regex, checked in the same position relative to the fence checks (after,
# so a `>` inside a fence is never treated as a blockquote marker, matching
# CommonMark and _iter_fence_and_quote_state's own docstring).
def strip_machine_payloads(src):
    out = []
    fence_char = ""
    fence_len = 0
    in_comment = False
    for raw in src:
        line = raw
        if in_comment:
            idx = line.find("-->")
            if idx == -1:
                out.append("")
                continue
            line = line[idx + 3:]
            in_comment = False
        if fence_char:
            # Reuses the same _fence_closes helper the review-data payload
            # scan above uses, so the two agree on where a fence closes
            # (gha#845 review, finding 1).
            if _fence_closes(line, fence_char, fence_len):
                fence_char = ""
                fence_len = 0
            out.append("")
            continue
        # The fence opener is tested before the comment scan, and no
        # `in_comment` short-circuit sits between them. An earlier draft had
        # that short-circuit, so a `<!--` on the opener line skipped the fence
        # check entirely and the fence body was classified (gha#819 review
        # round 2, finding 1). Removing it is what fixes that; the ordering
        # additionally keeps `<!-- x -->```json` from opening a fence, which
        # CommonMark does not treat as one either, since a fence must start
        # its line.
        #
        # Reuses the same _open_fence helper the review-data payload scan
        # above uses (gha#845 review, finding 1).
        opened = _open_fence(line)
        if opened:
            fence_char, fence_len = opened
            out.append("")
            continue
        if _BLOCKQUOTE_RE.match(line):
            # The whole line is blanked, not just the comment/keyword spans
            # within it, matching how the payload scan above treats a
            # blockquoted line -- a reviewer quoting a prior round's
            # heading or verdict keyword is citing it, not restating it, and
            # any in-progress HTML comment inside the quote does not carry
            # its open state into the next (possibly unquoted) line.
            out.append("")
            continue
        while True:
            opener = line.find("<!--")
            if opener == -1:
                break
            # From opener + 2, so the empty comments CommonMark allows,
            # `<!-->` and `<!--->`, terminate here too; treating them as
            # unterminated swallowed the rest of the review and could score a
            # later finding word clean (round 2, finding 3).
            closer = line.find("-->", opener + 2)
            if closer == -1:
                line = line[:opener]
                in_comment = True
                break
            # Joined with no separator, as a renderer joins them. Inserting a
            # space fabricates a word boundary, and that error direction can
            # invent a match rather than only lose one (round 2, finding 2).
            line = line[:opener] + line[closer + 3:]
        out.append(line)
    return out

# Inline code spans are quoted strings, not verdict statements (gha#827).
#
# strip_emphasis below deletes the tick CHARACTERS and classifies the words
# inside, so `NOT_CLEAN` -- a backticked identifier naming an instrument's
# output -- became the two words "NOT CLEAN" and matched the negated-positive
# pattern as a rejection. Because the scan is last-match-wins, that line
# outranked the `**Ready for merge**` line above it and flipped an approving
# review to needs-more-work (measured on Morrison-Lab/ai-config#3154, run
# 33832648873).
#
# This is the inline-code sibling of gha#819's fenced-block exclusion.
#
# (An earlier revision of this comment claimed run-claude-review-attempt's
# brief instructs the reviewer to wrap quoted verdict words in single
# backticks. That claim came from gha#827's issue body and does not hold:
# `grep -rn -i backtick .github/actions/run-claude-review-attempt/` returns
# nothing. The fix stands on its own -- quoting an identifier in backticks is
# ordinary Markdown, not a behaviour the brief induces -- but the false
# citation is removed rather than repeated.)
#
# The span is replaced by a placeholder word rather than deleted. Deleting it
# closes its neighbours up, and that direction can INVENT a match rather than
# only lose one: `no `x` findings` would become "no findings", which the
# negated-negative pattern reads as an affirmative clean statement. The
# placeholder blocks that, because noun_neg_gap_pattern admits only a fixed
# list of adjectives and "codespan" is not among them. It must also be a word
# no pattern here matches, which rules out the obvious "code".
#
# The placeholder is an ORDINARY word to pos_gap_pattern, which is deliberate
# and has one known cost. That pattern excludes "and", "but" and "whereas" as
# gap fillers, so a span whose entire content is one of those three words
# blocks a negated-positive match while unblanked and admits it once blanked:
# "not `and` ready for merge" scores needs-more-work where the unbackticked
# "not and ready for merge" scores ready-for-merge. Measured (gha#827 review).
#
# That is accepted rather than fixed, because both directions were weighed and
# this one errs safely. Choosing a placeholder from the excluded set would
# block the gap generally, so "not `really` clean" would stop matching and a
# genuine rejection would score CLEAN -- a PR merged over a rejection. The
# current choice errs the other way, toward a false rejection, which costs a
# re-review. The trigger is also an artificial sentence: any other span content
# behaves identically blanked or not.
#
# Newlines inside a span are preserved so the line COUNT does not change, which
# keeps this function's output line-aligned with its input.
#
# That is defensive rather than load-bearing, and saying so is the honest
# reading: no test distinguishes it. Three fixtures were tried against a
# mutation that drops the newlines and all three scored identically, because
# the result is re-split immediately below, so last_idx and the content slice
# stay self-consistent whatever the line count is. Keep the preservation --
# alignment with the source is worth having if anything here ever reports a
# line number -- but do not claim a verdict depends on it.
#
# Closing follows CommonMark rather than `\`[^\`]*\``: a span opens on a run of
# N backticks and closes only on a run of exactly N. The naive pattern matches
# the empty span between the two opening ticks of a ``..`` span and leaks the
# contents through, which is the same bug this repo already records for
# check-new-line-breaks' strip_inline_markup. An unclosed run is left alone.
def _scan_code_spans(text):
    out = []
    i = 0
    n = len(text)
    while i < n:
        if text[i] != "`":
            out.append(text[i])
            i += 1
            continue
        j = i
        while j < n and text[j] == "`":
            j += 1
        run = j - i
        close = -1
        k = j
        while k < n:
            if text[k] == "`":
                m = k
                while m < n and text[m] == "`":
                    m += 1
                if m - k == run:
                    close = k
                    break
                k = m
            else:
                k += 1
        if close == -1:
            out.append(text[i:j])
            i = j
            continue
        out.append(" codespan ")
        out.append("\n" * text[j:close].count("\n"))
        i = close + run
    return "".join(out).split("\n")

# A code span is INLINE content, so it cannot cross a blank line: CommonMark
# ends the containing paragraph there. Scanning the whole document as one flat
# string ignores that, and the consequence is a regression rather than a
# nicety -- two unrelated stray backticks in different paragraphs pair into a
# "span" that blanks everything between them, the real `### Verdict` heading
# included, scoring an approving review no-verdict.
#
# Reproduced during review of this change: a body reading "A note about the
# `foo flag." / blank / "### Verdict" / blank / "**Ready for merge**" / blank /
# "See the `bar setting." scored clean=false verdict=no-verdict before this
# split and clean=true verdict=ready-for-merge after it.
#
# Blank lines are emitted unchanged rather than fed to the scanner, so the line
# count is preserved here for the same reason it is preserved inside a span.
def strip_code_spans(src_lines):
    out_lines = []
    block = []

    def flush():
        if block:
            out_lines.extend(_scan_code_spans("\n".join(block)))
            del block[:]

    for line in src_lines:
        if line.strip():
            block.append(line)
        else:
            flush()
            out_lines.append(line)
    flush()
    return out_lines


header_regex = re.compile(
    r'^[ \t]*#{1,6}[ \t]+(\*\*)?verdict'
    r'|^[ \t>*_#-]*(\*\*verdict:?\*\*|\*\*verdict\*\*|verdict:)'
    r'|^[ \t>*_#-]*verdict[: \t*_-]*$',
    re.IGNORECASE
)


# nothing else), leaving the NEXT line as content_lines[0]. But a heading and
# its verdict written on the SAME line ("### Verdict: No action -- trivial",
# "**Verdict:** No action -- automated, trivial PR ...") is not heading-only,
# so it used to survive into content_lines[0] verbatim, WITH the "Verdict:"
# label still attached at the front. That label defeats the line-anchored
# no_action_anchor check below, which requires the verdict content itself to
# start the line -- and clean_kw carries no bare "no action" alternative to
# fall back on (gha#845's first review already removed it as unanchored).
# The fix strips a leading heading/label prefix from verdict_lines[0]
# specifically, so only the REMAINDER after "Verdict:" becomes
# content_lines[0], matching the heading-only case where that remainder was
# always on its own line.
_heading_prefix_re = re.compile(
    r'^[ \t>*_#-]*(?:\*\*)?verdict:?(?:\*\*)?[: \t*_-]*',
    re.IGNORECASE
)


def strip_emphasis(s):
    # Strip markdown bold, italic, strikethrough, code ticks so inline styling around words is normalized
    #
    # An underscore BETWEEN two alphanumerics is part of an identifier, not
    # emphasis around a word: NOT_CLEAN is one token, and splitting it into
    # "NOT CLEAN" is what let a bare (unbackticked) mention of an instrument's
    # output read as a rejection (gha#827). Markdown does not treat an
    # intra-word underscore as emphasis either, so this matches the renderer.
    #
    # Protecting it is enough on its own -- no separate guard is needed --
    # because `_` is a word character to `re`, so `\bnot\b` cannot match
    # inside the surviving NOT_CLEAN.
    #
    # The sentinel is NUL, which is safe here only because the read at the top
    # of this script replaces every NUL in the input with a space FIRST. A
    # printable stand-in would risk colliding with real content instead.
    #
    # That ordering is load-bearing rather than incidental. The replace below
    # cannot distinguish this sentinel from a NUL that was already in the text,
    # so without the read-time scrub a real one became an underscore and merged
    # two words of a genuine rejection into one token, scoring it clean
    # (gha#827 review). An earlier revision of this comment asserted NUL was
    # already stripped upstream; it is not, and the scrub is what makes the
    # claim true rather than a hope.
    s = re.sub(r'(?<=[A-Za-z0-9])_(?=[A-Za-z0-9])', '\x00', s)
    return re.sub(r'[*_~`]+', ' ', s).replace('\x00', '_')

def expand_contractions(s):
    contractions = [
        (r"\bisn['’]?t\b", "is not"),
        (r"\bwasn['’]?t\b", "was not"),
        (r"\baren['’]?t\b", "are not"),
        (r"\bweren['’]?t\b", "were not"),
        (r"\bdoesn['’]?t\b", "does not"),
        (r"\bdon['’]?t\b", "do not"),
        (r"\bdidn['’]?t\b", "did not"),
        (r"\bcan['’]?t\b", "can not"),
        (r"\bcannot\b", "can not"),
        (r"\bcouldn['’]?t\b", "could not"),
        (r"\bwon['’]?t\b", "will not"),
        (r"\bwouldn['’]?t\b", "would not"),
        (r"\bshouldn['’]?t\b", "should not"),
        (r"\bhasn['’]?t\b", "has not"),
        (r"\bhaven['’]?t\b", "have not"),
        (r"\bhadn['’]?t\b", "had not"),
        (r"\bain['’]?t\b", "is not"),
    ]
    for pattern, replacement in contractions:
        s = re.sub(pattern, replacement, s, flags=re.IGNORECASE)
    return s

aside_pattern = r'\s*[-,\(:;—–"\'«»“”‘’\[\]{}]\s*[^.!?\n]+?\s*[-,\):;—–"\'«»“”‘’\[\]{}]?\s*'
# gha#849: a disclaimer about a positive status (e.g. "not a claim that the PR is fully clean")
# is explanatory prose clarifying scope, neither an affirmative clean verdict nor a rejection.
# Breaking on disclaimer trigger phrases prevents pos_gap_pattern from bridging from "not" across
# the disclaimer into a positive target, avoiding a false needs-more-work rejection.
_DISCLAIMER_TRIGGER = (
    r'(?:'
    r'(?:an?\s+)?(?:claim|statement|assertion|guarantee|promise|endorsement|certification|indication|suggestion)\s+(?:that|of)\b|'
    r'(?:(?:to\s+)?(?:say|claim|assert|state|imply|suggest|mean|indicate)|claiming|asserting|stating|saying|guaranteeing|meaning|implying|suggesting|indicating)\s+that\b'
    r')'
)
disclaimer_break = rf'(?:and|but|whereas)\b|{_DISCLAIMER_TRIGGER}'
aside_without_disclaimer = rf'\s*[-,\(:;—–"\'«»“”‘’\[\]{{}}]\s*(?![^.!?\n]*{_DISCLAIMER_TRIGGER})[^.!?\n]+?\s*[-,\):;—–"\'«»“”‘’\[\]{{}}]?\s*'
pos_gap_pattern = rf'(?:{aside_without_disclaimer}|(?:\s+yet)?(?:\s+(?!(?:{disclaimer_break}))\w+)*\s*)'
noun_neg_gap_pattern = r'(?:\s+(?:actionable|blocking|open|remaining|new|unresolved|further|additional|other))*\s*'
pred_neg_gap_pattern = rf'(?:{aside_pattern}|(?:\s+(?:longer|currently|strictly|really|necessarily|at\s+present))*\s*)'

pos_neg_prefix = rf'\b(not|never|un-?|non-?|no\s+longer|without)\b{pos_gap_pattern}'
noun_neg_prefix = rf'\b(no|zero|0|without)\b{noun_neg_gap_pattern}'
pred_neg_prefix = rf'\b(no\s+longer|not|never|un-?|non-?)\b{pred_neg_gap_pattern}'
# The leading \b is load-bearing (gha#827 review). pos_gap_pattern ends in
# `\s*`, and its word repetition is `\w+`, so without a boundary here the regex
# backtracks INSIDE a word: "already" splits into the gap word "al" plus the
# target "ready", and any sentence of the form "... not ... already ..." after
# the verdict heading scored a rejection. Measured against origin/main, a body
# stating **Ready for merge** and then "The base was not already current, so I
# updated it." classified needs-more-work.
#
# This is a distinct root cause from the code-span blanking above -- it needs no
# backticks and no underscore -- but it is the same symptom, so a review body
# carrying both was still misclassified once the span fix alone was applied.
positive_targets = r'\b(ready\s+(?:for|to)\s+merge|ready(?!\s+(?:for|to)\b)|approved|clean|lgtm)'
noun_negative_targets = r'(findings|blocking\s+findings|blocking\s+issues|actionable\s+findings|blockers?|changes\s+(?:requested|required))'
pred_negative_targets = r'(needs\s+more\s+work|needs\s+work|blocked|impasse|deadlock|rejected|unapproved)'

negated_positive_phrases = re.compile(
    rf'{pos_neg_prefix}{positive_targets}\b',
    re.IGNORECASE
)
negated_negative_phrases = re.compile(
    rf'(?:{noun_neg_prefix}{noun_negative_targets}|{pred_neg_prefix}{pred_negative_targets})\b',
    re.IGNORECASE
)
non_clean_kw = re.compile(
    r'\b(needs\s+more\s+work|needs\s+work|changes\s+requested|changes\s+required|blocked|impasse|deadlock|rejected|unapproved)\b',
    re.IGNORECASE
)
clean_kw = re.compile(
    r'\b(ready\s+for\s+merge|ready\s+to\s+merge|approved|lgtm|no\s+findings|no\s+blocking\s+issues|no\s+blocking\s+findings|no\s+actionable\s+findings)\b|\bclean\b(?!\s+up\b)|\bpassed\b',
    re.IGNORECASE
)
# A disclaimer about a positive status (e.g. "not a claim that the PR is fully clean")
# is explanatory prose clarifying scope, neither an affirmative clean verdict nor a rejection (gha#849).
# Recognizing disclaimer spans ensures positive targets within the disclaimer clause do not
# override an earlier verdict (or get misread as a standalone clean claim) and prevents
# rejection classification.
# Reuses the same open word-skip and aside pattern that pos_gap_pattern uses, so adverb-interrupted
# disclaimers ("not merely a claim that...", "no guarantee that...") and aside-delimited
# disclaimers ("not, per the claim that X, clean") build disclaimer spans reliably.
_aside_delims = r'[-,\(:;—–"\'«»“”‘’\[\]{}]'
_aside_close = r'[-,\):;—–"\'«»“”‘’\[\]{}]'
_word_run = r'(?:\s+(?!(?:and|but|whereas)\b)\w+)*\s*'
_single_gap = rf'(?:{aside_pattern}|{_word_run})'
_disclaimer_targets = rf'(?:{positive_targets}|{clean_kw.pattern}|{negated_negative_phrases.pattern})\b'

# Case 1: Trigger in main clause ("not merely a claim that ... clean", "not a claim that, as noted, ... clean")
_pattern_main = (
    rf'\b(?:not|never|without|no)\b{_word_run}{_DISCLAIMER_TRIGGER}'
    rf'{_single_gap}{_disclaimer_targets}'
)

# Case 2: Trigger inside an aside ("not, per the claim that ..., clean", "not -- per the claim that ... -- clean")
_pattern_aside = (
    rf'\b(?:not|never|without|no)\b\s*{_aside_delims}\s*[^.!?\n]*?{_DISCLAIMER_TRIGGER}'
    rf'[^.!?\n]*?{_aside_close}\s*{_single_gap}{_disclaimer_targets}'
)

disclaimer_phrases = re.compile(rf'{_pattern_main}|{_pattern_aside}', re.IGNORECASE)
# "no action" and "does not need (code) review" used to sit inside clean_kw
# above, scanned against EVERY content line like any other keyword. Both
# read fine in the repo's triage-exemption template
# ("**No action -- automated, trivial PR that does not need code
# review**"), but a bare, unanchored "no action" also matches ordinary
# prose that has nothing to do with a verdict -- "No action has been taken
# since the last round" -- and because the scan is last-line-wins, that
# sentence appearing on a line AFTER a real "Changes requested" flipped the
# whole review clean=true (gha#845 review, finding 4).
#
# "does not need (code) review" is removed outright rather than anchored:
# unlike "no action", it has no fixed position in the triage template ("...
# that does not need code review"), so no anchor rules out "does not need
# review from a human once that's fixed" appearing as ordinary prose after
# a real rejection.
#
# "no action" is kept, but ONLY as a check against the verdict's own first
# content line (see first_nonempty_idx below) rather than as a mid-line
# alternative scanned against every line. That is the triage template's
# actual shape: the exemption is STATED as the verdict, not mentioned
# somewhere in the explanation below it. Restricting the anchor to the
# verdict line is what lets "No action has been taken since the last round"
# (a later, unrelated sentence) fail to match while "**No action --
# automated, trivial PR ...**" (the verdict line itself) still does.
#
# Being the FIRST word of the verdict line is necessary but not sufficient
# (gha#845 second review, finding 1): "No action was taken on the flaky
# test, but there are still open issues to resolve here." also starts with
# "no action", reads as ordinary triage prose rather than the clean
# exemption, and scored clean=true. The template's actual shape has "no
# action" stating the WHOLE verdict, with nothing left open after it -- so
# the anchor now requires the rest of that line to carry no still-open
# vocabulary (still_open_after_no_action) and no rejection keyword
# (non_clean_kw / negated_positive_phrases). Any of those firing means the
# line merely happens to start with the words "no action" while describing
# unresolved work, so the anchor does not classify and the normal keyword
# scan decides the line on its own -- which may still be "unrecognized" if
# nothing else in it matches either.
no_action_anchor = re.compile(
    r'^\s*no\s+action(?:\s+(?:needed|required|necessary))?\b',
    re.IGNORECASE
)
still_open_after_no_action = re.compile(
    r'\b(?:still|remain\w*|open|unresolved|outstanding|but|however|not\s+yet|pending)\b',
    re.IGNORECASE
)
footer_regex = re.compile(
    r'^[ \t>*_#-]*(\*\*)?(stopping\s+point|reviewed\s+commit|posted\s+by)\b',
    re.IGNORECASE
)


# gha#1894: "Needs more work. Ready for merge once fixed." states what approval
# would take, not an approval, yet the scan is last-match-wins and read it as
# clean. Two rules, by what comes before the positive phrase:
#
# - After a rejection, only a bare approval ("This is now ready for merge.")
#   overrides it. The ways to word a condition have no end, so this lists what
#   may surround the phrase and holds anything else, at the cost of a re-review.
# - With no rejection, only a condition that names an unfinished fix ("once the
#   typo is fixed", "after fixing it") withholds the approval, and only right
#   after the phrase or at the start of its sentence. Waiting on CI, on a
#   person, or on a merge time asks for no change, and finished work ("after all
#   findings have been addressed") is no condition.
_LIMIT = (
    r"\b(?:once(?!\s+(?:more|again)\b)|after|if|when(?!\s+you(?:\s+are|['’]re)\b)|until|unless|"
    r"as\s+(?:soon|long)\s+as|following|pending|provided|providing|assuming|"
    r"conditional(?:ly)?|contingent|subject\s+to)\b"
)
_FIX_STEM = r"(?:fix|address|correct|chang|up(?:dat)|add|handl|renam|re(?:solv|mov|stor|vert))"
_UNFINISHED_FIX = (
    rf"(?:{_LIMIT}\s+(?:[^,.;!?]*?(?:\b(?:is|are|gets?)|['’]s)\s+)?(?:\w+ly\s+)?{_FIX_STEM}e?d\b|"
    rf"{_LIMIT}\s+(?:{_FIX_STEM}ing\b|(?:you|the\s+author)\s+{_FIX_STEM}(?!\w*ed\b)))"
)
_FIX_COMES_AFTER_RE = re.compile(rf"[\s,(:;—–-]*(?:but\s+)?(?:only\s+)?{_UNFINISHED_FIX}", re.IGNORECASE)
_FIX_COMES_FIRST_RE = re.compile(rf"\W*(?:(?:but|and|so)\s+)?{_UNFINISHED_FIX}", re.IGNORECASE)
# The words a bare approval may hold beside the phrase itself.
_BARE_BEFORE_RE = re.compile(
    r"(?:\W|\b(?:this|it|the|pr|pull|request|change|changes|branch|code|diff|head|commit|round|"
    r"revision|version|hotfix|verdict|status|current|latest|updated|and|but|so|therefore|overall|"
    r"is|are|looks|look|now|"
    r"again|fully|all|i|consider)\b)*",
    re.IGNORECASE,
)
_BARE_AFTER_RE = re.compile(
    r"(?:\W|\b(?:now|again|once\s+(?:again|more)|as\s+is|to\s+me|when\s+you\s+are|when\s+you['’]re|"
    r"all\s+(?:clear|good|set)|"
    r"(?:no|zero)\s+(?:\w+\s+)?(?:blockers|comments|concerns|findings|issues|problems))\b)*",
    re.IGNORECASE,
)
# Finished work asks for nothing: "tests were added", "with the latest fixes".
_FINISHED_RE = re.compile(
    rf"\b(?:is|are|was|were|been)\s+(?:\w+ly\s+|now\s+|all\s+)?{_FIX_STEM}e?d\b|"
    r"\bwith\s+(?:the\s+)?(?:latest|new|recent)\s+(?:fix(?:es)?|changes|commits?|push)\b",
    re.IGNORECASE,
)
# What still asks for something: in a clause before a bare approval, and in the
# sentence or list item after it.
_ASKS_BEFORE_RE = re.compile(
    rf"{_LIMIT}|\b(?:with|without|just|please|must|should|need\w*|{_FIX_STEM}\w*)\b", re.IGNORECASE
)
_ASKS_NEXT_RE = re.compile(
    rf"\W*(?:{_LIMIT}|(?:just|please|but|only|except)\b|"
    rf"{_FIX_STEM}e?\s+(?:the|this|that|these|those|it|your|an?|all|both)\b|.*\b(?:must|should|needs?)\b)",
    re.IGNORECASE,
)


def is_conditional(before, after, following, rejected_before):
    """Whether the text around a positive phrase makes it no verdict.

    `before` and `after` hold the rest of the phrase's line, joined to the lines
    its paragraph continues on. `following` is the next line when it is a list
    item, and is empty otherwise.
    """
    # 400 characters is longer than a sentence, and keeps a long line fast.
    before = re.split(r"[.!?](?=\s|$)", before[-400:])[-1]
    sentence, *rest = re.split(r"[.!?](?=\s|$)", after[:400])
    # What comes next: "Ready for merge. Once the typo is fixed."
    next_text = next((text for text in [*rest, following[:400]] if text.strip()), "")
    *clauses, own_clause = re.split(r"[,;]", before)
    if rejected_before:
        return not (
            _BARE_BEFORE_RE.fullmatch(own_clause)
            and _BARE_AFTER_RE.fullmatch(sentence)
            and not _ASKS_BEFORE_RE.search(_FINISHED_RE.sub("", ",".join(clauses)))
            and not _ASKS_NEXT_RE.match(next_text)
        )
    return bool(
        _FIX_COMES_FIRST_RE.match(before.split(";")[-1])
        or _FIX_COMES_AFTER_RE.match(sentence)
        or ("," not in next_text and _FIX_COMES_FIRST_RE.match(next_text))
    )


def classify_prose_lines(src_lines):
    """Scan lines for a verdict heading/label and classify its prose conclusion.

    Returns (clean_val, slug_val) if a verdict statement is recognized.
    Returns (None, "no-verdict") if no header or content lines exist.
    Returns (None, "unrecognized") if a header exists but states no recognized polarity.
    """
    last_idx = -1
    for i, line in enumerate(src_lines):
        if header_regex.search(line):
            last_idx = i

    if last_idx == -1:
        return None, "no-verdict"

    verdict_lines = src_lines[last_idx:]
    content_lines = []
    # Indices of content lines that continue the line before them, so that a
    # condition is still seen when its sentence wraps (gha#1894).
    continues = set()
    # Indices of list items on the line right after another content line.
    items = set()
    prev_blank = True
    for _vl_idx, line in enumerate(verdict_lines):
        joined_to_prev, prev_blank = not prev_blank, not line.strip()
        if re.search(r"^[ \t>*_#-]*verdict[: \t*_-]*$", line, re.IGNORECASE) or \
           re.search(r"^[ \t]*#{1,6}[ \t]+(\*\*)?verdict[: \t*_-]*$", line, re.IGNORECASE):
            continue
        stripped = line.strip()
        if not stripped:
            continue
        if _vl_idx == 0:
            remainder = _heading_prefix_re.sub("", stripped, count=1).strip()
            if remainder:
                content_lines.append(remainder)
            continue
        if joined_to_prev and content_lines:
            is_item = re.match(r"(?:[-*+]|\d+[.)])\s|#", stripped)
            (items if is_item else continues).add(len(content_lines))
        content_lines.append(stripped)

    if not content_lines:
        content_lines = [l.strip() for l in verdict_lines if l.strip()]

    if not content_lines:
        return None, "no-verdict"

    first_nonempty_idx = None
    for _cl_idx, _cl in enumerate(content_lines):
        if strip_emphasis(_cl).strip():
            first_nonempty_idx = _cl_idx
            break

    last_verdict = None
    for line_index, line in enumerate(content_lines):
        if footer_regex.search(line):
            continue

        norm_line = expand_contractions(strip_emphasis(line))
        neg_pos_spans = []
        neg_neg_spans = []
        disclaimer_spans = []
        line_matches = []

        for m in disclaimer_phrases.finditer(norm_line):
            disclaimer_spans.append((m.start(), m.end()))

        if line_index == first_nonempty_idx:
            m = no_action_anchor.match(norm_line)
            if m:
                rest = norm_line[m.end():]
                # Only classify as skipped when the "no action" specifically refers
                # to the PR itself being closed/merged or review being skipped,
                # not when a clean verdict mentions a past merge in prose (e.g.
                # "**No action needed** — the fix was already merged in a previous commit.")
                if re.search(r'\b(?:pr\s+(?:is\s+)?(?:already\s+)?(?:closed|merged)|pr\s+(?:closed|merged)|review\s+(?:is\s+)?skipped)\b', rest, re.IGNORECASE):
                    line_matches.append((m.start(), "false", "skipped"))
                elif not still_open_after_no_action.search(rest) and \
                   not non_clean_kw.search(norm_line) and \
                   not negated_positive_phrases.search(norm_line):
                    line_matches.append((m.start(), "true", "ready-for-merge"))
            elif re.search(r'^\s*(?:review\s+(?:is\s+)?skipped\b|skipped\b.*?\bpr\b.*?\b(?:closed|merged)\b|(?:this\s+)?pr\s+(?:is\s+)?(?:already\s+)?(?:closed|merged)\b)', norm_line, re.IGNORECASE):
                line_matches.append((0, "false", "skipped"))

        for m in negated_positive_phrases.finditer(norm_line):
            if any(start <= m.start() < end for start, end in disclaimer_spans):
                continue
            neg_pos_spans.append((m.start(), m.end()))
            matched_text = m.group(0).lower()
            slug = "needs-more-work"
            if "approved" in matched_text:
                slug = "rejected"
            line_matches.append((m.start(), "false", slug))

        for m in negated_negative_phrases.finditer(norm_line):
            if any(start <= m.start() < end for start, end in disclaimer_spans):
                continue
            neg_neg_spans.append((m.start(), m.end()))
            line_matches.append((m.start(), "true", "ready-for-merge"))

        for m in non_clean_kw.finditer(norm_line):
            if any(start <= m.start() < end for start, end in neg_neg_spans):
                continue
            text_matched = m.group(1).lower()
            slug = "needs-more-work"
            if re.search(r"\bchanges\s+(?:requested|required)\b", text_matched):
                slug = "changes-requested"
            elif re.search(r"\bblocked\b", text_matched):
                slug = "blocked"
            elif re.search(r"\b(impasse|deadlock)\b", text_matched):
                slug = "impasse"
            elif re.search(r"\b(rejected|unapproved)\b", text_matched):
                slug = "rejected"
            line_matches.append((m.start(), "false", slug))

        for m in clean_kw.finditer(norm_line):
            if any(start <= m.start() < end for start, end in neg_pos_spans):
                continue
            if any(start <= m.start() < end for start, end in neg_neg_spans):
                continue
            if any(start <= m.start() < end for start, end in disclaimer_spans):
                continue
            text_matched = m.group(0).lower()
            if re.match(r"ready|approved|lgtm|clean", text_matched):
                before, after = norm_line[:m.start()], norm_line[m.end():]
                if line_index in continues:
                    before = expand_contractions(strip_emphasis(content_lines[line_index - 1])) + " " + before
                if line_index + 1 in continues:
                    after += " " + expand_contractions(strip_emphasis(content_lines[line_index + 1]))
                rejected_before = any(
                    pos < m.start() and clean_val == "false" for pos, clean_val, _ in line_matches
                ) or (last_verdict is not None and last_verdict[0] == "false")
                following = content_lines[line_index + 1] if line_index + 1 in items else ""
                if is_conditional(before, after, following, rejected_before):
                    continue
            if text_matched == "passed":
                # Ignore incidental test/CI/suite passed occurrences
                prefix = norm_line[:m.start()]
                if re.search(r"\b(?:test|tests|suite|check|checks|ci|run|step|pipeline|build|workflow)\s*$", prefix, re.IGNORECASE):
                    continue
            slug = "ready-for-merge"
            if re.search(r"\bapproved\b", text_matched):
                slug = "approved"
            elif re.search(r"\bclean\b", text_matched):
                slug = "clean"
            line_matches.append((m.start(), "true", slug))

        if line_matches:
            line_matches.sort(key=lambda x: x[0])
            _, clean_val, slug_val = line_matches[-1]
            last_verdict = (clean_val, slug_val)

    if last_verdict is not None:
        return last_verdict, None
    return None, "unrecognized"

# gha#845: the structured review-data payload states its own verdict, and a
# machine reader should trust that field rather than re-derive it from prose.
# This runs BEFORE strip_machine_payloads (below) discards the payload, and
# before the prose scan, because the payload is the more authoritative
# source when both are present -- a body whose prose says "Ready for merge"
# but whose payload says NOT_CLEAN (a stale caption on a re-run, for
# instance) is classified from the payload, not the prose.
#
# The payload is read only from lines that are neither fenced nor
# blockquoted (gha#845 review, finding 1): a `<!-- review-data: ... -->`
# that appears only inside a `> ...` blockquote or a fenced code block is
# someone QUOTING an earlier (possibly stale) payload, not stating the live
# one -- the same reasoning strip_machine_payloads's own comment already
# gives for why quoted/fenced prose isn't a verdict statement. Blockquoted
# and fenced lines are blanked before the marker search, reusing the fence
# tracking strip_machine_payloads uses below, so the two cannot disagree
# about what counts as fenced.
_payload_candidate_lines = [
    ("" if (in_fence or quoted or _INDENTED_RE.match(line)) else line)
    for line, in_fence, quoted in _iter_fence_and_quote_state(text.splitlines())
]
_payload_candidate_text = "\n".join(_payload_candidate_lines)


def _payload_names_head():
    """Whether the last review-data payload names HEAD_SHA in full (gha#1021).

    Full 40-hex on both sides, not a prefix: a 7-hex prefix of a PR's own
    head can be ground out cheaply, and the reviewer is handed the full SHA.
    """
    head = head_sha_param.strip().lower()
    if not re.fullmatch(r'[0-9a-f]{40}', head):
        return False
    markers = list(re.finditer(r'<!--\s*review-data:\s*', _payload_candidate_text, re.IGNORECASE))
    if not markers:
        return False
    try:
        obj, _ = json.JSONDecoder().raw_decode(_payload_candidate_text, markers[-1].end())
    except (ValueError, TypeError):
        return False
    sha = obj.get("commit_sha") if isinstance(obj, dict) else None
    return isinstance(sha, str) and sha.strip().lower() == head

# Only the LAST such comment counts, matching the prose scan's own
# last-match-wins rule elsewhere in this file. Any block that fails to parse
# as JSON, lacks a schema_version key, or carries a verdict outside
# CLEAN/NOT_CLEAN falls through to the prose scan unchanged -- this is a
# fast path for a well-formed payload, not a replacement for the fallback.
#
# The JSON body is located with json.JSONDecoder().raw_decode rather than a
# regex (gha#845 review, finding 2): a non-greedy `(.*?)\s*-->` regex cannot
# tell a "-->" INSIDE a JSON string value from the marker's own closing
# delimiter, and truncates at the first one it finds -- a NOT_CLEAN payload
# whose "note" field happened to contain the three characters "-->" produced
# invalid JSON, silently fell back to the prose scan, and could misclassify
# a review the payload had already marked NOT_CLEAN as ready for merge.
# raw_decode parses exactly one JSON value starting at a given index and
# does not care what a string's contents look like, so it has no such blind
# spot.
_payload_marker_re = re.compile(r'<!--\s*review-data:\s*', re.IGNORECASE)
_payload_markers = list(_payload_marker_re.finditer(_payload_candidate_text))
payload = None
# Set only when a superseding heading stands the fast path down; it is the
# floor the prose scan falls back to when it recognises no polarity.
superseded_payload = None
if _payload_markers:
    _decoder = json.JSONDecoder()
    _start = _payload_markers[-1].end()
    try:
        _decoded, _end = _decoder.raw_decode(_payload_candidate_text, _start)
    except (ValueError, TypeError):
        _decoded = None
    else:
        # Require that only whitespace and the comment's own closing "-->"
        # follow the parsed object -- anything else means the marker wasn't
        # actually followed by a single well-formed `{...} -->` comment, and
        # the object that happened to parse starting at that offset isn't
        # trustworthy just because it parsed.
        if re.match(r'\s*-->', _payload_candidate_text[_end:]):
            payload = _decoded

    # gha#857 review, finding 1: the payload belongs to its own block, and
    # gha#850 lets a later complete block ride along in the same posted text.
    # A verdict heading after the last marker means that block's own statement
    # is the live one, so the fast path stands down and the prose scan decides
    # instead. That scan is last-match-wins, stripping code spans before machine
    # payloads so an unterminated `<!--` inside an inline code span does not blank
    # following lines (gha#862).
    #
    # Accepted trade-off: an unclosed backtick in the same paragraph block as a
    # payload or verdict heading will pair with a closing backtick across them
    # and blank the intervening text. Because CommonMark breaks code spans at
    # blank lines (§6.2), this cannot cross paragraph boundaries.
    # When the swallowed span consumes a heading and no other verdict-bearing
    # text survives elsewhere in the body, losing the heading defaults to
    # fail-closed (`clean=false verdict=no-verdict`). However, if an earlier
    # verdict heading exists in a preceding block, swallowing a subsequent
    # retraction's heading and polarity keyword leaves that earlier verdict
    # as the last surviving match (a pre-existing residual of strip_code_spans,
    # tracked as a multi-heading intra-paragraph blanking limitation).
    #
    # A sibling residual: the text searched above is fence-blanked over the
    # WHOLE posted body, where the jq resets fence state per block, so an
    # unclosed fence anywhere between the payload and a later retraction blanks
    # that retraction's heading and the fast path never stands down.
    #
    # Searching from the marker's end rather than from the parsed object's is
    # safe because a raw newline cannot appear inside a JSON string, so `^`
    # never matches inside the payload body. It also costs nothing to be wrong
    # about, since the guard below runs only when the JSON parsed.
    if payload is not None and _SUPERSEDING_HEADING_RE.search(
        _payload_candidate_text[_payload_markers[-1].end():]
    ):
        # Held rather than discarded (round 5, finding 1). Standing the fast
        # path down hands the answer to a scan that can return `unrecognized`,
        # and a confirming tail -- `### Verdict` over "Unchanged after a second
        # read" -- states no polarity the scan recognises. Discarding outright
        # therefore reddened an approving review nobody had retracted, which is
        # the direction the emphasis rule above was tightened to avoid. The
        # prose wins whenever it says anything; this is the floor under it.
        superseded_payload = payload
        payload = None

    # gha#863: a label-form verdict tail (e.g. `Verdict:`, `**Verdict:**`) that
    # genuinely contradicts the earlier payload's polarity stands the fast path
    # down so the prose scan decides. Confirming tails (e.g. `Verdict: unchanged
    # after a second read`, `Verdict: Ready for merge` after a CLEAN payload)
    # do NOT contradict in polarity (the former states no recognized polarity so
    # _tail_verdict is None; the latter states matching polarity), so the fast path
    # remains active.
    # We do not use a naive confirming keyword regex across the tail text, which
    # would cause an incidental word like 'stands' or 'remains' elsewhere in a
    # rejection tail to suppress contradiction detection and reintroduce false-CLEAN.
    if payload is not None and _end is not None:
        _closer_match = re.match(r'\s*-->', _payload_candidate_text[_end:])
        if _closer_match:
            _tail_text = _payload_candidate_text[_end + _closer_match.end():]
            if _SUPERSEDING_LABEL_RE.search(_tail_text):
                _tail_lines = strip_machine_payloads(strip_code_spans(_tail_text.strip().splitlines()))
                _tail_verdict, _ = classify_prose_lines(_tail_lines)
                if _tail_verdict is not None:
                    _tail_clean = _tail_verdict[0]
                    # Check if payload polarity contradicts tail polarity:
                    _p_field = payload.get("verdict") if isinstance(payload, dict) else None
                    if isinstance(_p_field, str):
                        _pv = _p_field.strip().upper()
                        _findings = payload.get("findings")
                        _f_empty = _findings is None or (isinstance(_findings, list) and len(_findings) == 0)
                        _p_clean = (_pv == "CLEAN" and _f_empty)
                        _p_not_clean = (_pv == "NOT_CLEAN")
                        _p_skipped = (_pv == "SKIPPED")
                        if (_p_clean and _tail_clean == "false") or (_p_not_clean and _tail_clean == "true") or (_p_skipped and _tail_clean == "true"):
                            superseded_payload = payload
                            payload = None
if isinstance(payload, dict) and "schema_version" in payload:
    verdict_field = payload.get("verdict")
    if isinstance(verdict_field, str):
        payload_verdict = verdict_field.strip().upper()
        if payload_verdict == "CLEAN":
            # A CLEAN verdict with actual findings attached is internally
            # inconsistent, so it is not trustworthy as a fast path -- fall
            # through to the prose scan rather than inventing a NOT_CLEAN
            # this code never observed (gha#845 review, finding 3).
            # NOT_CLEAN is trusted regardless of findings: a rejection with
            # no listed findings is still a rejection.
            findings = payload.get("findings")
            findings_is_empty = findings is None or (
                isinstance(findings, list) and len(findings) == 0
            )
            commit_sha = payload.get("commit_sha")
            commit_is_unknown = (
                (commit_sha is None and "commit_sha" in payload)
                or (isinstance(commit_sha, str) and commit_sha.strip().lower() in ("unknown", "", "null", "none", "<sha>"))
            )
            if findings_is_empty and not commit_is_unknown:
                record("true", "ready-for-merge")
            # else: falls through to the prose scan.
        elif payload_verdict == "SKIPPED":
            record("false", "skipped")
        elif payload_verdict == "NOT_CLEAN":
            record("false", "needs-more-work")
        # Any other verdict value falls through to the prose scan.

# gha#1021: an unclosed fence can hide BOTH the verdict and the payload.
#
# A review that quotes a diff in a ```diff fence, where one context line of the
# diff is itself a fence (one leading space, then three backticks), has that
# block closed early, because CommonMark allows up to three spaces before a
# closing fence. The diff's own final fence line then opens a fence that never
# closes, and every line after it -- verdict heading and payload included --
# is fenced. The scans above blank fenced lines, so the review classified
# no-verdict and require-clean-verdict failed on an approving review
# (Morrison-Lab/mds#194, head 775e349). GitHub renders that comment the same
# way, so the fence handling above is correct and stays as it is.
#
# So when neither scan found a verdict, and the text ends inside a fence that
# never closes, blank only that fence's opening line and classify the result
# again, by re-running this whole script over it. A re-run rather than a
# second payload reader, so every existing guard applies to the revealed text
# by construction: the payload fast path, the gha#857 heading and gha#863
# label supersession checks, the prose scan, and record()'s gha#965
# unreviewed-commits checks. An earlier draft read the hidden payload
# directly and turned a hidden retraction into a false CLEAN (gha#1021
# review).
#
# The revealed text is still what GitHub renders as a code block, so the
# re-run reports a clean verdict only when the review's own last payload names
# the head commit in full (record() enforces it in the child);
# a non-clean verdict stands as it is, being the safe direction.
#
# Which fence: the one holding the LAST unquoted review-data marker, with no
# re-run when that marker is visible, and only when its opener is bare (no
# info string), since the stray line this failure produces
# is the quoted diff's own closing fence. The fence need not run to the end of
# the text: in the measured case a later ```json opener did not close it, but
# the json block's closer did, so the hidden region ends there. The residual
# is a deliberate bare-fenced example payload that names the head in full on
# a review with no verdict of its own; the re-run would read it. The re-run
# never re-runs itself.
_RERUN_MARKER_RE = re.compile(r' {0,3}<!--\s*review-data:', re.IGNORECASE)


def _fence_walk(src):
    """Return (fenced line indices, opener of the fence holding the last
    unquoted marker, or None when that marker is not fenced)."""
    fenced = set()
    fence_char, fence_len, opener, target = "", 0, None, None
    for i, line in enumerate(src):
        if fence_char:
            fenced.add(i)
            if _fence_closes(line, fence_char, fence_len):
                fence_char, fence_len, opener = "", 0, None
            elif _RERUN_MARKER_RE.match(line):
                target = opener
            continue
        if _BLOCKQUOTE_RE.match(line):
            continue
        if _RERUN_MARKER_RE.match(line):
            # The last marker is visible, so whatever a fence hides above it
            # is not the review's own payload (round 2, N1).
            target = None
            continue
        opened = _open_fence(line)
        if opened:
            fenced.add(i)
            (fence_char, fence_len), opener = opened, i
    return fenced, target


def unclosed_fence_rerun():
    if _UNFENCED_RERUN or not re.fullmatch(r'[0-9a-fA-F]{40}', head_sha_param.strip()):
        return
    src = text.splitlines()
    parent_fenced, target = _fence_walk(src)
    opener = target
    if opener is not None and _FENCE_CLOSE_RE.match(src[opener]) is None:
        # An opener with an info string (```json, ```html) is a block the
        # reviewer meant as code; only a bare one is the stray closer this
        # failure produces.
        opener = None
    self_path = os.environ.get("CLASSIFY_SELF", "")
    if opener is None or not os.path.isfile(self_path):
        return
    src[opener] = ""
    # Blanking one opener re-pairs every fence after it, so the child could
    # fence a line GitHub shows, such as a no-new-diff claim gha#965 must see.
    # The re-run may only reveal lines, never hide one (round 2, N2).
    child_fenced, _ = _fence_walk(src)
    if child_fenced - parent_fenced:
        return
    import subprocess
    import tempfile
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8") as tf:
        tf.write("\n".join(src) + "\n")
    try:
        env = dict(os.environ, GITHUB_OUTPUT="/dev/null")
        out = subprocess.run(
            ["bash", self_path, tf.name, str(unreviewed_commits), head_sha_param, "--unfenced-rerun"],
            env=env, capture_output=True, text=True, timeout=60,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return
    finally:
        os.unlink(tf.name)
    got = dict(l.split("=", 1) for l in out.splitlines() if "=" in l)
    if got.get("clean") in ("true", "false") and got.get("verdict") not in (None, "", "no-verdict", "unrecognized"):
        _emit(got["clean"], got["verdict"])

lines = strip_machine_payloads(strip_code_spans(text.strip().splitlines()))
last_verdict, prose_reason = classify_prose_lines(lines)
if last_verdict is None and prose_reason == "no-verdict":
    unclosed_fence_rerun()
    record("false", "no-verdict")

if last_verdict is not None:
    record(*last_verdict)

# A superseding heading stood the fast path down and the prose that followed it
# states no polarity, so there is nothing to prefer the prose FOR. Falling back
# to the payload keeps the pre-gha#857 answer instead of inventing a red check
# (round 5, finding 1). A retraction that does state a polarity never reaches
# here, because last_verdict is set.
# The SAME trust criteria the primary path applies, not a weaker set. payload is
# whatever raw_decode returned, so it is captured before any isinstance check --
# a JSON array or string reached `.get` and killed the run with a traceback, and
# a dict with no schema_version was trusted here while the primary path refuses
# it, turning a payload neither contract accepts into an asserted clean verdict
# (round 6, findings 1 and 2).
if isinstance(superseded_payload, dict) and "schema_version" in superseded_payload:
    _sp = superseded_payload.get("verdict")
    if isinstance(_sp, str):
        _sp = _sp.strip().upper()
        if _sp == "CLEAN":
            _f = superseded_payload.get("findings")
            _commit = superseded_payload.get("commit_sha")
            _c_unknown = (
                (_commit is None and "commit_sha" in superseded_payload)
                or (isinstance(_commit, str) and _commit.strip().lower() in ("unknown", "", "null", "none", "<sha>"))
            )
            if (_f is None or (isinstance(_f, list) and len(_f) == 0)) and not _c_unknown:
                record("true", "ready-for-merge")
        elif _sp == "SKIPPED":
            record("false", "skipped")
        elif _sp == "NOT_CLEAN":
            record("false", "needs-more-work")

unclosed_fence_rerun()
record("false", "unrecognized")
EOF

