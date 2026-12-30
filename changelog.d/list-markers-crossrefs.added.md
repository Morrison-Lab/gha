- `check-list-markers` also flags a line that opens with a cross-reference
  written as `(@sec-foo)`, `@sec-foo.`, or `@sec-foo)`,
  in a list item or at the start of a block (gha#3236).
  Pandoc reads it as the marker of a numbered example,
  so it starts a list there and breaks every other use of that label on the page.
  The check also no longer reads a table caption that opens with `:`,
  or a line inside a paragraph, as a list item.
