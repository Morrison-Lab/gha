# Notes: `check-duplicate-roxygen`

## Design

  `check-duplicate-roxygen/` bundles the composite action, parser script, and pytest suite for detecting duplicate roxygen documentation and recommending consolidation via `@inheritParams` or `@inheritDotParams`;

## Tests

`check-duplicate-roxygen/tests/test_check_duplicate_roxygen.py` is a pytest
suite testing roxygen block parsing, function signature extraction, duplicate parameter detection across functions and files, recommendation formulation (`@inheritParams` and `@inheritDotParams`), opt-out directives, and diff-scoping.
Run it with `python3 -m pytest check-duplicate-roxygen/tests/ -v`.
