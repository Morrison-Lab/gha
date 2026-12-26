- `check-list-markers` also flags a line that is only an ordered-list marker,
  such as `10.` or `(b)`, which Pandoc reads as the start of a list and does
  not print.
  The rule moved here from csci201g's
  `tools/check_bare_number_answers.py` (Morrison-Lab/mcsg#452).
