# Notes: `check-avoided-words`

## Design

- `check-avoided-words/` (Python, stdlib only, psw#418) flags words a style source advises against on a line a PR adds in a `.qmd` or `.md` file:
  `above` or `below` used for a place in the document, `just`, `easy` and `easily`, time-relative words such as `currently` and `recently`, and a generic placeholder set such as `domain A`.
  The sources are the Google developer documentation style guide's word list and "Timeless documentation" page.
  It loads `check-write-idiom`'s engine (`scan_markdown`, `run_check` and `main` take a scanner, env prefix and wording) instead of copying it, so the diff model and Markdown masking (added lines only, moved lines exempt, skip-not-fall-back, warn-only by default) live in one place, and its env vars use the `CAW_` prefix.
  Its `paragraphs` input (`off` by default, `warn`, or `fail`; gha#2269) also reads the unchanged lines of a paragraph or list item the diff edits.
  The engine does this (`edited_paragraphs`), so another check that loads it only has to declare the input and set its `<PREFIX>PARAGRAPHS`,
  unless its scanner sets `wants_scope`.
  It stays off by default because the annotation gate fails on a warning too.
  Keep the three directories together: `check-avoided-words/check-avoided-words.py` finds the engine at `../check-write-idiom/check-write-idiom.py`, which takes its git and diff helpers from `../check-common/diffscope.py` (gha#1856).
