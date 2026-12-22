- `student-qmd` now reads a code fence that opens a list item, such as `c.` followed by a fence.
  It took the item's closing fence for an opening one, and so dropped the next question from the student copy
  (gha#1380).
  It reads one after a footnote or a `~` definition marker too, and refuses one after a task-list box.
  It also refuses such a fence when the block is not closed before its list item ends,
  since Pandoc then reads the lines after it as text and an answer there could be copied.
  For the same reason it refuses a block that shows a `:::` line
  when its fence is one Pandoc may read as text, such as a tilde fence with no blank line before it.
