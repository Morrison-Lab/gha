- In the docs and `examples/`, 16 more workflows now pin `@v3` instead of `@v2`,
  because their reference pages document inputs that `@v2` lacks, such as `runs-on` (gha#2367).
  `audit_capability_versioning_docs.py` now also reads the reference pages.
