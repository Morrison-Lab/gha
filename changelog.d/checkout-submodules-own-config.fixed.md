- **`checkout-submodules` no longer writes to a self-hosted runner's shared `~/.gitconfig`**,
  so jobs that run at once no longer fail with "could not lock config file" (gha#2415).
  The submodule token now goes in a config file of the job's own, which the runner deletes when the job ends;
  before, it stayed in the runner's home.
  Later steps in the job read that file through `GIT_CONFIG_COUNT`.
  With git older than 2.31 the token still goes to `~/.gitconfig`.
