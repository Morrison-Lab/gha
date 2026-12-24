# Notes: `check-unexplained-choices`

## Design

- `check-unexplained-choices/` (Python, stdlib only) takes its git, diff, file, and path-ignore helpers from `check-common/diffscope.py` (gha#1856), so keep `check-common` beside it.
  With `model-settings` (off by default, gha#1428) it also warns, whatever `fail` says, about a number given to a model setting, such as `C=1e6`.
  `model_settings.py` lists the names: `CLEAR` ones count in any call, `SHARED` ones only in a call that `MODEL_CALL_RE` matches.
