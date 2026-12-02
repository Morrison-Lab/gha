- `check-term-links` no longer reads inline math as prose when an inline R expression sits next to a `$` delimiter, as in ``$p = `r 0.5`$``.
  The code span used to be blanked with spaces first, which left a space at the `$` and stopped the math from matching (#1143).
  A `$` right before inline R that opens no math, such as the currency dollar in ``a fee of $`r fee` ``, still leaves the words after it as prose.
  `mdmask.mask_markdown_line` and `mdmask.mask_code_spans` take a fill character for this.
