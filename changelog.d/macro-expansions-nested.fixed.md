- `check-macro-expansions` now reads a macro's body with the argument-free macros in it expanded,
  so `\nonnegints` is suggested for `\mathbb{Z}_{\geq 0}` as well as for `\bbZ_{\geq 0}` (#2263).
  On the lds notes this adds 44 suggestions to the 590 the check already made.
