- `preview-deploy.yml` no longer overlooks a GitHub Pages build that is moving between the `queued` and `in_progress` states,
  which let a preview push cancel a build that was seconds from going live (gha#3413).
  The preview comment now also says that the link shows the new version once a GitHub Pages build that includes it succeeds.
