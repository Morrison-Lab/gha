# Notes: `check-one-div-per-subfile`

## Design

  `check-one-div-per-subfile/` (Python, stdlib only, gha#1092) bundles the composite action, script, and pytest suite
  for flagging a `_subfiles/_*.qmd` file that holds more than one top-level fenced div when a PR adds a line to it.
  It takes the same diff model, but a touched file is judged whole, because a div opens far above the line that changed,
  and it is warn-only by default (`fail: false`), since the layout predates the rule and the rename sweep is separate work.
  Nested divs, `rem-source-` remarks, blockquoted divs, HTML comments and `include` shortcodes do not count,
  any `_*.qmd` under a `_subfiles` directory is a subfile (the name form is not checked),
  and a touched subfile with an unclosed div, code fence or HTML comment is reported too (an error under `fail`);
