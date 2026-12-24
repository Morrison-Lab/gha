# Notes: `check-wikipedia-further-reading`

## Design

  `check-wikipedia-further-reading/` (Python, stdlib only, gha#1093) bundles the composite action, script, and pytest suite for flagging a Wikipedia citation or link in a Further reading list item;
  it copies `check-literal-math-letters/`'s diff model (added lines only, moved lines exempt, skip-not-fall-back) but blocks by default (`fail: true`),
  and takes its git, diff, and file helpers from `check-common/diffscope.py` (gha#1856), so keep `check-common` beside it;
