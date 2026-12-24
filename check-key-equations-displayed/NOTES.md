# Notes: `check-key-equations-displayed`

## Design

- `check-key-equations-displayed/` (Python, stdlib only) takes its git calls and diff parser from `check-common/diffscope.py` and its code-span masking from `check-common/mdmask.py` (gha#1856), so keep `check-common` beside it.
