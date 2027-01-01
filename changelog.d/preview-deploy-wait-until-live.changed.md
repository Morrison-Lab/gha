- `preview-deploy.yml` now posts the preview-link comment once the preview is live, waiting up to `live-wait-minutes` (default 5) after the push (gha#3415).
  It reads a stamp file from the preview's URL, so it needs no new permission.
  A timeout posts the link anyway, with the old note that the page goes live within a few minutes.
