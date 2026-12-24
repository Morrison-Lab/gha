- **`CLAUDE.md` holds only what every session needs** (gha#1861).
  It went from 509 KB to about 34 KB.
  Each capability's notes are now in a `NOTES.md` in its own directory,
  and lessons, long procedures, and notes on workflows are in `docs/`.
  The new `audit_agent_context.py` fails CI when `CLAUDE.md` passes 40,000 characters
  or a file under `docs/` has no link from it.
