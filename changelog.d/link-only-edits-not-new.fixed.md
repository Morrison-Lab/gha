- `check-exercise-question-paragraph`, `check-exercise-ends-with-task`, `check-exercise-background`, `check-def-wiktionary`, and `check-serial-comma` no longer judge a paragraph or div as new when the diff only moves its lines or repoints their inline links (`diffscope.DeletedTexts`).
- `check-removed-content` joins lines with newlines, not spaces, before it drops inline math.
  A lone `$` on one changed line (such as R inline code, `` `r py$b0` ``) paired with one on another file's line and blanked every word between them, so a link-only PR reported 21 sentences as removed.
