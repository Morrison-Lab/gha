# Notes: `check-term-links`

## Design

  `check-term-links/` (Python, stdlib only, gha#1078) bundles the composite action, script, and pytest suite
  for flagging a defined term whose first use in a div, or in each section, outside divs, is not linked to its definition,
  and a bold term no definition div covers.
  It learns its terms from the scanned files (`#def-` div titles and bold terms, and the text of links to `#def-` anchors),
  reports only added lines,
  and skips when there is no base to diff against, like `check-literal-math-letters/`.
  Its `link-terms.py` writes the links the check asks for, loading the check by path so it links exactly the uses the check flags,
  and links each definition on the first notes site, in the order given, whose published `anchor-index.json` holds it;

- `check-term-links/` (Python, stdlib only) takes its git, diff, and listing helpers from `check-common/diffscope.py` (gha#1856), so keep `check-common` beside it.
  Its `paths-ignore` still ignores what is under any pattern, not only under a bare directory.
