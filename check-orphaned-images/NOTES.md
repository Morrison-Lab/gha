# Notes: `check-orphaned-images`

## Design

  `check-orphaned-images/` (Python, gha#960) matches image FILE NAMES rather
  than resolved paths, because resolving every YAML, Lua and CSS reference is
  what a render does, and is warn-only by default for the same reason:
  a name search cannot see a computed name;

- `check-orphaned-images/` (Python) takes its git and path-ignore helpers from `check-common/diffscope.py` (gha#1856), so keep `check-common` beside it.
