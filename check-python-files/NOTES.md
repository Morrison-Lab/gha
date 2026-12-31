# Notes: `check-python-files`

## Design

- It shares its line selection and its Ruff call with `check-python-qmd-chunks`,
  in `check-common/rufflint.py`.
  The lab configuration stays in `check-python-qmd-chunks/ruff.toml`, the one copy of psc's `python/ruff.toml`.
- It judges added lines only.
  On 2026-12-30 the lab configuration gave 2,048 findings in lds's 94 Python files,
  and 21,134 in this repository's 607, so a check of whole files would block every pull request.
- This repository does not run it on its own pull requests.
  gha's scripts use longer lines than the lab's 80 columns, and they must run on Python 3.9.
- lds runs scripts under `chapters/_subfiles/` from its pages.
  They use names that the page defines and end plot calls with a semicolon,
  so files that match `page-scripts` get `rufflint.PAGE_IGNORES`.
- Six sites hold the same synced `anchor-index.py`, which each site may not edit.
  `check-common/synced.py` finds such copies through the sync's manifest, as `check-pr-size` does.
- A finding counts by its first line, except I001, which Ruff puts at the top of the import block.
  Counting every line of a finding would bring up an old `if` statement when a line inside it changes.

## Tests

`python3 -m pytest check-python-files/tests/` needs the packages in `content-checks/requirements.txt`.
