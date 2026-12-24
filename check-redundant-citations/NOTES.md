# Notes: `check-redundant-citations`

## Design

  `check-redundant-citations/` (Python, stdlib only, gha#1105) bundles the composite action, script, and pytest suite
  for flagging a source cited twice, with the same locator, in one div or passage;
  it takes the same diff model and is warn-only by default (`fail: false`), because the same key twice is sometimes right,
  and takes its git and file helpers from `check-common/diffscope.py` (gha#1856) and its diff parser from `check-write-idiom`'s engine, so keep both directories beside it;
