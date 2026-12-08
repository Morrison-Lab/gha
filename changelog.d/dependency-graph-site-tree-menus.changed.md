- `build-dependency-graph` now ships `Morrison-Lab/lds`'s builder and drawing script,
  so every notes site can draw lds's site-wide tree.
  The tree has radial, rings, and layered layouts.
  It groups by module and page, and each page can show a graph of its prerequisites.
  The builder records the sidebar's modules and each div's `position` on its page in `dependency-graph.json`,
  and the action installs PyYAML to read the sidebar.
