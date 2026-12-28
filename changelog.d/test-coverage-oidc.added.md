- The `test-coverage` action takes `use-oidc: true`, which uploads to Codecov with the job's OIDC token, so a private repository needs no `CODECOV_TOKEN` (gha#2971).
  The calling job must grant `id-token: write`.
  It is off by default, and the reusable workflow does not offer it, because a wider permission there would stop every current caller.
