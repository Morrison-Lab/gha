# Notes: `check-figure-keys`

## Design

- `check-figure-keys/` (Python, stdlib only, gha#2568, from the week diagrams on Morrison-Lab/csci201's calendar, psw#864) flags a Mermaid flowchart whose visual styles carry meaning but whose caption never says what each one means.
  It reads `{mermaid}` chunks and the `.mmd` files their `file:` option names, and finds four encodings: dotted links beside solid ones, thick links beside thin ones, node colors that differ, and bold nodes beside plain ones.
  An encoding counts only when the diagram uses two or more of its styles, so one style used throughout needs no key; invisible links, text links, and arrows inside labels are not styles.
  A key counts when a word for the style ("dashed", "thick", "shaded", a color name, "bold") appears in the `fig-cap`, in the caption of an enclosing `#fig-` div, or in up to three lines of text before the fence, not across an earlier fence.
  Measured 2026-12-21 with `whole-tree: true`: 18 findings in csci201 and none in mcs, dsc, or ifp, which hold no Mermaid diagram.
  Of the 18, 13 are the week diagrams (dashed links in 8, fills in 5, under a caption that keys only bold), 1 is an unkeyed thick border on the course-chain diagram, and 4 are dashed links whose key sits in a list more than three lines above the section.
  Those 4 are why it is warn-only by default (`fail: false`): whether a key placed further away is close enough is the writer's judgment.
  It takes the diff model of `check-equation-labels`: a diagram is reported when a PR adds any of its lines, moved lines are exempt, and a missing base skips rather than falling back.
  The allow comment needs a reason, on the line before the fence or before the `#fig-` div: `<!-- check-figure-keys: allow: <reason> -->`.
  Its reference page holds the writer and reviewer instructions.
  It takes its git helpers from `check-common/diffscope.py` and its masking from `check-common/mdmask.py`, so keep `check-common` beside it.
  Its env vars use the `CFK_` prefix.

## Tests

`check-figure-keys/tests/test_check_figure_keys.py` is a pytest suite over
the motivating csci201 diagram (dashed arrows under a caption that keys only bold),
each encoding (dashed links, thick links, `linkStyle`, fills that differ through `style`, `classDef`, `class`, and `:::`, and bold nodes),
the forms that need no key (one style used throughout, an invisible link, text links, arrows inside a label, a `classDef default` on every node),
where a key counts (the `fig-cap`, a `#fig-` div's caption, and up to three lines before the fence, but not across an earlier fence, in a comment, or in `fig-alt`),
which fences are read (`{mermaid}` and plain `mermaid` flowcharts, a `file:` diagram, not a `sequenceDiagram`),
the allow comment with its required reason,
diff scoping in throwaway git repos, the skip, the whole-tree mode, `paths-ignore`,
`main()`'s exit codes, and the defaults that the script, `action.yml`, and the reusable workflow must agree on.
Six mutations were confirmed to turn it red:
requiring one value instead of two, accepting an allow comment with no reason,
dropping the window of lines before the fence, reading every link as solid,
ignoring `fig-cap`, and letting the window cross an earlier fence.
CI runs it in the `figure-keys` job in `_selftest-content-checks.yml`,
followed by a whole-tree call over this repository and real
`uses: ./check-figure-keys` calls over a staged page.
