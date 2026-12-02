- `preview-deploy.yml`: the `deploy` job no longer joins the shared `gh-pages`
  concurrency group, so a burst of deploys for different PRs no longer cancels
  all but the newest while they wait, which left their previews at 404
  ([gha#1759](https://github.com/Morrison-Lab/gha/issues/1759)).
  Each PR writes only its own `pr-preview/pr-<N>/` directory, and the deploy
  rebases and retries a rejected push, so pushes stay safe without the group.
  The workflow-level group still keeps one deploy per PR.
