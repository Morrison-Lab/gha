# Notes: `check-citation-placement`

## Design

- `check-citation-placement/` (Python, stdlib only, gha#2346 part 1, from Ezra's question of 2026-12-15 on Morrison-Lab/lads#16, "why is the citation in the middle of the phrase") flags a bracketed citation that follows a bold or italic term inside a div whose id prefix is in `prefixes` (default `def`) while the sentence goes on after it, such as `A **unit vector** [@key] is a vector ...`.
  The citation then splits the defined phrase, where psw's "place a citation right after the claim it supports" puts it at the end of the sentence or clause.
  Up to eight words may sit between the term and the citation (`an **operation** on $S$ with $k$ inputs [@key] is ...`), across line breaks within a paragraph, but not a copula such as "is", which starts the claim the citation may close.
  A citation followed by `.`, `:`, `;`, `!`, `?`, `)`, `]`, or the end of the paragraph passes, and so does a cross-reference such as `[@def-x]`.
  A citation right after an alias passes too: psw's "Cite an alias directly" writes `also called the **alias** [@key]`, and the check used to fail that form in the middle of a sentence (gha#3022).
  An alias is a bold term with an earlier bold term in its paragraph.
  The verb after the citation tells it from a second defined term, as in `A **unit vector** [@key] is ...`.
  That test is a heuristic: a second defined term with another verb after its citation passes, as in `... of **elements** [@key] contains ...`.
  It reads paragraphs with math, code spans, comments, fences, display math, headings, and front matter masked, and an id-less div takes the kind of the div around it.
  The gap words must be separated by whitespace and end before whitespace or a bracket, which keeps the match linear: the first draft let a word split two ways and hung on a long paragraph.
  Measured 2026-12-15 with `whole-tree: true`: 96 hits in mcs, 85 in lads, 61 in mds, 13 in pds, 11 in lds, 4 in ifp, 2 in ids, and none in sds or gha.
  A sample of 34 read by hand was all the shape the rule forbids, so it blocks by default (`fail: true`).
  A finding is in scope when a PR adds the citation's line or the term's line, moved lines are exempt, and a missing base skips rather than falling back.
  The allow comment needs a reason, on the citation's line or the line before: `<!-- check-citation-placement: allow: <reason> -->`.
  Its reference page holds the writer and reviewer instructions.
  It takes its git helpers from `check-common/diffscope.py` and its masking from `check-common/mdmask.py`, so keep `check-common` beside it.
  Its env vars use the `CCP_` prefix.

## Tests

`check-citation-placement/tests/test_check_citation_placement.py` is a pytest suite over
the flagged forms (a bold term, an italic term, a gap of words, a line break, a nested id-less div, `prefixes`, and the shape from each of lads#16 and mcs#242),
the unflagged ones (a citation that ends the sentence, a citation before a colon, a copula in the gap, a cross-reference, a paragraph break, an alias, and a div outside `prefixes`),
the skips (fences, display math, headings, front matter, and the allow comment, whose reason is required),
a 4000-word paragraph that must scan in linear time,
`main()`'s exit code with `fail` on (the default) or off, the scope (a finding counts when only the term line is added), and the defaults that the script, `action.yml`, and the reusable workflow must agree on.
CI runs it in the `citation-placement` job in `_selftest-content-checks.yml`, followed by a whole-tree call over this repository and real
`uses: ./check-citation-placement` calls over a staged page.
