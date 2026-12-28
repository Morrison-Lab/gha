- `check-pr-concerns` counts `dependency-graph.js` as infrastructure in any folder.
  dds, lds, rme, and win keep that synced file in `chapters/`,
  so the weekly sync pull request, which changes it with the program in `tools/`, failed as a mix
  ([win#236](https://github.com/Morrison-Lab/win/pull/236)).
