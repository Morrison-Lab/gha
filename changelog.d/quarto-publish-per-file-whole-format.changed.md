- `quarto-publish`: a format listed in both `formats` and `per-file-formats` now renders only one file at a time.
  Under `parallel-formats` it keeps its own unsharded job in `formats`'s order,
  so html can render one page per process and still win the merge of `search.json` and `sitemap.xml`
  (Morrison-Lab/mds#964, where one process over 72 html pages ran Deno out of its 12 GB heap).
