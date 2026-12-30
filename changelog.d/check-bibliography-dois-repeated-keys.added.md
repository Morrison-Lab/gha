- `check-bibliography-dois` warns in its log when one `.bib` file defines the same key more than once,
  names the line of each copy, and says whether the copies are the same (gha#3244).
  Pandoc shows only the last copy, so an edit to an earlier one never reached the page.
  The new input `fail-on-repeated-keys` (`bib-fail-on-repeated-keys` in the `check-quarto-*` suites)
  makes a repeated key fail the check.
