- `check-bibliography-dois` fails when one `.bib` file defines the same key more than once,
  names the line of each copy, and says whether the copies are the same (gha#3244).
  Pandoc shows only the last copy, so an edit to an earlier one never reached the page.
