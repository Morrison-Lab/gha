- **`check-title-references` gives no warning about a site that publishes no `anchor-index.json`**.
  A link to such a site, `dds` for one, warned on every pull request that edited its page,
  and `annotation-gate` then failed ([lds#4341](https://github.com/Morrison-Lab/lds/pull/4341)).
  An index that exists but cannot be read still warns.
