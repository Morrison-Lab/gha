- `check-definition-equations` now also fails a formula with no left-hand side in a table's "Definition" or "Formula" column,
  such as `$\fitted_i - \outvar_i$`,
  unless another cell of the row shows the symbol.
  `<!-- def-lhs-ok: reason -->` in the row exempts it.
