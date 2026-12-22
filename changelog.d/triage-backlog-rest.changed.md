- `triage-backlog` reads and labels issues through `gh api`,
  so the same script also runs where `gh issue` is refused, such as a Claude cloud session
  (Morrison-Lab/ai-config#6700).
  Its summary counts each API call.
