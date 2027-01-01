# Notes: `check-heading-siblings`

## Design

- `check-heading-siblings/` (Python, stdlib only) takes its git, diff, and path-ignore helpers from `check-common/diffscope.py`, and the paths it searches for an include from `check-common/includes.py` (gha#1856), so keep `check-common` beside it.
- Quarto 1.11.10 reads every include whose path has no leading `/` from the folder of the page it renders (gha#3429), so `expand` passes the page down to the files it includes (gha#3431).
