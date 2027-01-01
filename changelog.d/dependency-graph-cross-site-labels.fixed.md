- `build-dependency-graph`: the graph now has an edge for a label on another lab site (`@sds:def-bias` or `[the bias](@sds:def-bias)`),
  and for a link to a page in a folder of another site, such as `https://morrison-lab.github.io/lds/chapters/big-ideas.html#def-risk`.
  Before, it read neither form ([#3398](https://github.com/Morrison-Lab/gha/issues/3398)).
  The page and title behind a label come from the other site's `anchor-index.json`, which the builder caches for an hour in `.quarto/cross-site-xrefs/`.
  With no network and no cached copy, those labels add no edge, and the builder prints a warning.
