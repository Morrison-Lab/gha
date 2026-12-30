- `check-macro-expansions` no longer suggests a macro for a power or an index that goes on after the macro's own form ends,
  unless that form ends with an argument, which can be longer than the text that matched.
  It suggested `\invn`, an inverse, for `x^{-1/2}`, and `\sumin` for `\sum_{i=1}^{n-1}` (#3225).
