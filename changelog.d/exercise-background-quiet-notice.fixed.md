- `check-exercise-background` no longer prints its "No #def- titles found"
  notice on a run with no scanned lines to judge.
  A repository with no definitions yet got the notice on every pull request,
  and an annotation gate that counts notices failed on it
  (Morrison-Lab/dsa#15, Morrison-Lab/afl#18).
