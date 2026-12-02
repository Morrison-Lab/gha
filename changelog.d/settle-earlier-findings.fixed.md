- `claude-code-review`: each review round now settles the previous round's findings (gha#2270).
  The prior review context asks the reviewer to list each finding of the last round
  that was not clean under `### Earlier findings`,
  and to mark it fixed, rebutted, or still open, judged against the head.
  The context now carries the last five replies from the repository's owners, members, and collaborators,
  so a rebuttal posted as a PR comment reaches the reviewer.
  `classify-review-verdict.sh` reads a CLEAN review that admits it left earlier findings unsettled
  ("I did not recheck them", "Whether the earlier findings are still open is not settled by this review")
  as `unsettled-prior-findings`, which is not clean.
  The review prompt also asks for the active voice, a named actor, and an answer to each question the review raises,
  following psw's "Writing for code review and software" chapter.
