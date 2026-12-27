- `check-literal-math-letters` now flags a deprecated macro on an added line by default:
  `deprecated-files` defaults to `latex-macros/interpretations.tsv`, which `content-checks` also uses.
  A repository without that file skips the rule, and `deprecated-files: ''` turns it off.
  (Part of [macros#417](https://github.com/Morrison-Lab/macros/issues/417).)
- `check-literal-math-letters` now prints a deprecated macro's whole instruction, not only its first replacement,
  and suggests `\noise` for `\varepsilon` instead of the deprecated `\eps`.
