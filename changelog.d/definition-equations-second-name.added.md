- `check-definition-equations` now warns about a `#def-` div whose defining equation has only another symbol on its right side,
  such as `\Est{\balacc} \eqdef \Est{\TPR}_{\mathrm{macro}}` (gha#3348).
  `<!-- def-second-name-ok: reason -->` exempts a definition,
  and the new `second-name` input can turn the rule off or let it block.
