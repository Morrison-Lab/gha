- `check-macro-expansions` also reports two macros that print the same symbol in one expression,
  such as `\Pr{\Noise \le \noise}`, which a reader sees as "Pr(ε ≤ ε)" (gha#3128).
