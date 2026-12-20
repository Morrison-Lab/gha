- **Incremental `preview` keeps pages' code**
  ([#2539](https://github.com/Morrison-Lab/gha/issues/2539)).
  After an incremental preview, the next full preview could show a page with no visible code,
  because the page's slides had overwritten its frozen result.
  An incremental preview now drops each rendered page's frozen result,
  and the incremental cache key gains a `v2`, so caches saved before the fix are not reused.
