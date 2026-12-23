- Every caller stub in `examples/`, and every caller shown in the docs, now states its `permissions:`
  (gha#2005, gha#2408).
  A copy of a stub that stated none failed `lint-workflows` in the consumer's repository, on zizmor's `excessive-permissions` audit.
  The stubs of `check-news`, `check-paired-file-change`, `lint-changed-files`, and `lint-changed-lines` also grant the `pull-requests: read` they need,
  which a repository whose token defaults to `contents: read` did not give them.
  `audit_example_stubs.py` fails a new stub or documented caller that states none,
  and the selftest checks that each stub grants what the workflow it calls needs.
