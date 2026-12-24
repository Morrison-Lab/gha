- **`audit_agent_context.py` keeps `CLAUDE.md` small** (gha#1861).
  This repository's CI fails when `CLAUDE.md` passes 40,000 characters,
  when a file under `docs/` has no link from it,
  and when a relative link in `CLAUDE.md`, `docs/`, or a `NOTES.md` names a missing file.
