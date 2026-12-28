- `triage-backlog`: a title that only names a topic, such as "Write up the deadlock postmortem", is no longer `P1`.
  A dry run prints commands you can paste, `--dry-run` without `--apply` is an error,
  `--json --apply --dry-run` keeps standard output valid JSON,
  a malformed `--input` file gives a message, and a truncated fetch exits 3 instead of 2
  (Morrison-Lab/ai-config#5385).
