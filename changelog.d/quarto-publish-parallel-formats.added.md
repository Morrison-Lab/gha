- `quarto-publish.yml` takes `parallel-formats` and `per-file-shards`:
  each entry of `formats`, and shares of the `per-file-formats` pass,
  render in parallel jobs that a `merge` job puts back together before the deploy,
  so a large site's publish takes the slowest job's time rather than the sum
  ([gha#1420](https://github.com/Morrison-Lab/gha/issues/1420)).
  The `merge` job saves the union of every job's freeze results,
  and the plan refuses `incremental-cache` and an `html` entry listed after another format.
  The `quarto-publish` composite gains `per-file-shard`, `skip-project-render`, and `freeze-cache-save` for it.
