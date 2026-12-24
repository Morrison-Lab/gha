# Notes: `check-figure-alt-text`

## Design

- `check-figure-alt-text/` (Python, stdlib only, gha#2510, from the 2026-12-17 course-development gap review, WCAG 2.1 SC 1.1.1) flags a Markdown image with empty alt text and no `fig-alt` attribute, an `<img>` with no `alt` (`alt=""` passes as decorative), and an executable chunk whose label starts with `fig-` or that sets `fig-cap` with no `fig-alt`.
  It reads chunk options from `#|`, `%%|`, and `//|` lines and from the chunk header, in either spelling (`fig-alt`, `fig.alt`), and skips non-executable fences, code spans, and HTML comments.
  A finding is reported when a PR adds any of its lines (for a chunk, any line from fence to fence), moved lines are exempt, and with no base it skips rather than falling back.
  Measured 2026-12-17 with `whole-tree: true`: 20 hits in csci201 (Mermaid diagrams), 1 in dsc, none in mcs, ifp, dsa, afl, mcsg, or gha, all true.
  A `fig-alt` written as a YAML list or block scalar (indented `#|` lines under the key), an `{...}` attribute block, and an `<img>` tag can each span lines, and each counts.
  The first measurement (29 in dsc, 6 in mcs) was taken before that and read no hit; all 6 in mcs and 28 in dsc were such multi-line alt text.
  It blocks by default (`fail: true`), and it checks presence, not quality, so its reference page tells reviewers to read the alt text.
  It takes its git helpers from `check-common/diffscope.py` and its masking from `check-common/mdmask.py`, so keep `check-common` beside it.
  The allow comment needs a reason, on the flagged line or the line before (a chunk's opening fence): `<!-- check-figure-alt-text: allow: <reason> -->`.
  Its env vars use the `CFA_` prefix.

## Tests

`check-figure-alt-text/tests/test_check_figure_alt_text.py` is a pytest suite over
the three findings (an image with empty alt text, an `<img>` with no `alt`, and a figure chunk with no `fig-alt`),
the clean forms beside them (alt text, a `fig-alt` attribute, `alt=""`, a chunk with `fig-alt` in either spelling),
chunk options read from `#|`, `%%|`, and `//|` lines and from the chunk header,
what is not read (non-executable fences, code spans, and comments),
the allow comment with its required reason,
diff scoping in throwaway git repos, the skip, the whole-tree mode, `paths-ignore`,
`main()`'s exit codes, and the defaults that the script, `action.yml`, and the reusable workflow must agree on.
CI runs it in the `figure-alt-text` job in `_selftest-content-checks.yml`,
followed by a whole-tree call over this repository and real
`uses: ./check-figure-alt-text` calls over a staged page.
