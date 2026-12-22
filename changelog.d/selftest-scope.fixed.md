- **The selftests no longer annotate this repository's own files on every pull request.**
  Each step that sets `whole-tree: 'true'` on a check with a `globs` or `paths` input is now limited to its fixture,
  or says why it reads the whole tree,
  the `check-ai-tells` self-scan reads only added lines,
  and `audit_selftest_scope.py` fails a new step that is not
  ([gha#2567](https://github.com/Morrison-Lab/gha/issues/2567)).
