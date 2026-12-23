- **A slow Ubuntu mirror no longer stalls the R setup.**
  apt leaves a mirror only when it fails, so jobs that install R sat at 50 kB/s until their time limit.
  Before setting up R, `preview`, `quarto-publish`, `spellcheck`, `test-coverage`, `check-extra`, `check-ai-tells`,
  `lint-changed-files`, `lint-changed-lines`, and `check-bibliography-dois` now run `scripts/pick-apt-mirror.sh`,
  which times each mirror for at most 5 seconds and puts a fast one first.
  It changes only a GitHub-hosted Ubuntu runner's mirror list (gha#2626).
- **More of the actions' helper scripts are found in a job with a `container:`.**
  Steps that built a script's path from `github.action_path`, which holds the host's path there, now use `$GITHUB_ACTION_PATH`.
  The Julia and cluster steps of `preview` and `quarto-publish` still use the old form.
