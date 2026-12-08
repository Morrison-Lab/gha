- `build-dependency-graph`: a nested include that starts with `/`, such as mds's `{{< include /mds/_subfiles/... >}}`,
  now resolves against the Quarto project root, as Quarto resolves it, so the divs it holds reach the graph.
  A tree that joins several sites also says how many of its boxes each site defines.
  Both came from mds's copy, so mds can vendor this one without losing them (Morrison-Lab/lds#2412).
