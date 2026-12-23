- **`student-qmd` starts Quarto far fewer times** (gha#2702).
  One `quarto render` call renders every student file,
  each still alone in its own directory,
  and one Pandoc call prints all of a source's answers instead of one call each.
  What the check covers is unchanged.
