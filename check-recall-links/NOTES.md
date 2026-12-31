# Notes: `check-recall-links`

## Design

- `check-recall-links/` (Python, stdlib only, gha#2451, from Ezra's pick of 2026-12-14 in the lds project) fails a recall div (`::: {.recall}`) that links to no definition: no `@def-x`, no `@site:def-x`, and no Markdown link whose target holds `#def-`.
  A recall div restates, in a page's own notation, a definition made on another page or site, so the link to the original is what makes it a recall rather than an unsourced definition.
  A link anywhere inside the div counts, nested divs included, but not one in code or an HTML comment.
  A recall div is reported when a PR adds any line from its opening to its closing fence, moved lines are exempt, and a missing base skips rather than falling back.
  It blocks by default (`fail: true`).
  The allow comment needs a reason: `<!-- check-recall-links: allow: <reason> -->`.
  It may sit inside the div or on the line before the opening fence.
  Its reference page holds the writer and reviewer instructions.
  It takes its git helpers from `check-common/diffscope.py` and its masking from `check-common/mdmask.py`, so keep `check-common` beside it.
  `mdmask.RECALL_DIV_RE` decides which divs are recall divs, here and in `check-term-links` and `check-informal-definitions` (gha#3342).
  Change that pattern, not one check.
  `mdmask.DIV_OPEN_RE` and `mdmask.DIV_CLOSE_RE` find the div fences, here and in the main scan of `check-informal-definitions` (gha#3343).
  Both first pass an opening line whose brace is still open to `mdmask.join_div_attrs`,
  which joins the attribute lines that go on from it, as Pandoc 3.10 reads them (gha#3346).
  `check-term-links` and `commentary_rules.py` read a fence followed by any text as an opening, so a line that Pandoc reads as prose, such as `::: recall x`, can still divide the checks.
  Its env vars use the `CRL_` prefix.
