# Notes: `check-one-function-per-file`

## Design

  `check-one-function-per-file/` bundles the composite action, parser script, and pytest suite for enforcing single function definitions per file;

## Tests

`check-one-function-per-file/tests/test_check_one_function_per_file.py` is a pytest
suite testing the top-level function parsers across Python (AST), R (brace/paren depth, backtick names, lambdas),
Shell (parameter expansion protection), JavaScript/TypeScript (generics, block comment stripping with line preservation),
and Julia (multiple dispatch deduplication), along with opt-out header directives and defaults-agreement.
Run it with `python3 -m pytest check-one-function-per-file/tests/ -v`.
