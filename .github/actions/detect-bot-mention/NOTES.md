# Notes: `.github/actions/detect-bot-mention`

## Design

- `.github/actions/detect-bot-mention/` -- wraps
  `scripts/detect-bot-mention.sh`, which decides whether a body carries an
  `@claude` mention that is actually addressed to the bot rather than quoted
  while writing about it.
  `claude.yml` calls it from a cheap `mention-filter` job, for all four
  reactive events, and gates the expensive agent job on that job's
  `proceed` output (gha#554).
  It shares `strip-non-invoking-markup.sh` with `detect-review-request`
  (gha#342).
  **Its bias is the opposite of that script's, and the two must not be
  harmonized on this point.**
  There a false positive suppresses the agent's reply to a real question, so
  the matcher is deliberately narrow; here a false negative means a genuine
  request is silently ignored, so the gate answers "run" whenever *any*
  mention survives stripping, and treats an empty result (the step did not
  run, or failed) as "run" too.
  That is also why the matching stays plain-substring and case-insensitive,
  mirroring the `contains()` call it backs: a word-boundary rule would buy
  very little and risk exactly the false negative this bias rules out.
  The caller-side job `if:` and `mention-filter`'s own `if:` still test the
  raw body, because a GitHub expression cannot strip Markdown, so a quoted
  mention still starts the filter job (a billed runner minute).
  What it no longer starts is the expensive `claude` job: no caller checkout,
  no model invocation, no review re-dispatch.
  An allowlisted `issues.assigned` event is exempt from the mention check
  (gha#552) and still proceeds with no mention anywhere in the issue.

## Tests

`.github/workflows/scripts/tests/run-detect-bot-mention-tests.sh` covers the
quoted-mention gate the same way, and `review-fail-check` also calls
`detect-bot-mention` through two real `uses:` steps -- one quoted mention, one
genuine -- for the same `github.action_path`-resolution proof.
Both directions are asserted deliberately: the only behaviour this gate can
cause is a skip, so the negative case is the bug and the positive case is what
stops the fix from silencing real requests.
Read its `true` rows as the guard rails rather than as filler.
