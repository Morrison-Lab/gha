- **`check-fragments` on `check-quarto-links` accepts a link to a heading that holds `--`, `...`, or an HTML entity.**
  Pandoc turns these into a typographic character before it makes the heading's id,
  so the id of `# Student--teacher training` is `studentteacher-training`.
  The check expected `student--teacher-training`, reported the correct link, and passed the dead one.
  It now also reads an id that touches a class, as in `{.wide#sec-x}`,
  and keeps an accented first letter in an id
  ([gha#3452](https://github.com/Morrison-Lab/gha/issues/3452)).
