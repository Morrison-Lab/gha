# `mark-preview-pages`

`preview-deploy.yml` runs this on the downloaded preview before it pushes to `gh-pages`.

- **It runs in the deploy half, not the build half,**
  so it covers every caller, including those that build with their own workflow.
- **It does not reuse `inject-canonical-urls`.**
  That action fails on a page with no `<head>` or `<title>`,
  and a preview can hold HTML fragments.
- **It never follows a symlink.**
  The artifact comes from the pull request's own build, and this job can write to the repository.
- **Only the Analytics loader is removed.**
  The inline `gtag()` calls stay, and do nothing without it.
- **Do not also block previews in `robots.txt`.**
  A crawler that may not fetch a page never sees its `noindex` tag
  ([Google's documentation](https://developers.google.com/search/docs/crawling-indexing/block-indexing)).

## Tests

`python3 .github/actions/mark-preview-pages/tests/test_mark_preview_pages.py`
