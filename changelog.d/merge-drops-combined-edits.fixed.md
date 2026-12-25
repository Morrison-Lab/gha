- **`check-merge-drops` no longer reports a line when the merge combined both sides' edits to it** (#2844).
  When one side changed a link in a line and the other side replaced a number in it with inline code,
  a merge that kept both edits was reported as a drop.
  The check now merges the two versions itself, word by word,
  and passes the line only when the merge holds exactly that result.
- **`check-merge-drops` accepts a reason for an intended drop** (#2844).
  A line `merge-drop-ok: <merge sha> <reason>` in a later commit's message keeps that merge's drops in the job summary
  and raises no warning or failure for them.
