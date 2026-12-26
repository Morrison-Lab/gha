- **`quarto-publish.yml`: a caller can require its pre-render artifact** (gha#2839).
  With `require-pre-render-artifact: true`, a failed download of `pre-render-artifact` fails the build and nothing is deployed.
  By default the run stays green, and the deploy removes the published copies of the artifact's files.
