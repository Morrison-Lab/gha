- `check-macro-expansions` now reports a matrix entry when a letter follows it.
  In `a_{ij} b_{jk}` it reported only `\genentb`, and in `a_{ij} x_j` nothing;
  it now reports `\genent` in both (#3215).
