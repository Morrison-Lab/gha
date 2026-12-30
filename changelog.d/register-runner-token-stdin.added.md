- `scripts/register-self-hosted-runner.sh` can register a runner on a host where `gh` is not logged in (gha#3246).
  With `RUNNER_TOKEN_STDIN=1` it reads the registration token from standard input and calls `gh` for nothing.
  The caller then checks that the runner group admits private repositories only, and says so with `RUNNER_GROUP_IS_PRIVATE=1`.
- The same script sets up a runner that only submits to the clusters with `RUNNER_NO_DEFAULT_LABELS=1`,
  and `RUNNER_PATH` chooses the PATH that a runner's jobs get.
