- **`preview.yml` and `quarto-publish.yml`** --
  take `post-render-command`, a shell command that edits the rendered site under `$SITE_DIR`
  before it is uploaded or deployed (#1030).
  A site that adds its own banners, or renders a second profile into the same site,
  no longer needs a job of its own that downloads the artifact, edits it, and uploads it again.
