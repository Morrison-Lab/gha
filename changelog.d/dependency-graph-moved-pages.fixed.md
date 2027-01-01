- `build-dependency-graph`: when a definition on another lab site has moved to a new page there, a link to its old page now draws its edge to the new page,
  which that site's `anchor-index.json` names.
  Before, the edge went to the page in the link, where the graph shows a second box for the definition ([#3402](https://github.com/Morrison-Lab/gha/issues/3402)).
