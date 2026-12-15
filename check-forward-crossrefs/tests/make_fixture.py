"""Write a two-page fixture site for the check-forward-crossrefs selftest.

The first page cites a table that only the second page defines, and mentions
a two-word term that only the second page defines, so a whole-tree run finds
two forward references.

Usage: python3 make_fixture.py <directory>
"""

import sys
from pathlib import Path

CONFIG = """project:
  type: website
website:
  sidebar:
    contents:
      - first.qmd
      - second.qmd
"""

FIRST = """---
title: First
---

The numbers come from @tbl-counts.

A loss function measures the cost of an error.
"""

SECOND = """---
title: Second
---

| a | b |
|---|---|
| 1 | 2 |

: Counts {#tbl-counts}

::: {#def-loss-function}
#### Loss function

A **loss function** maps a prediction and an outcome to a cost.
:::
"""


def main() -> None:
    root = Path(sys.argv[1])
    root.mkdir(parents=True, exist_ok=True)
    (root / "_quarto-website.yml").write_text(CONFIG, encoding="utf-8")
    (root / "first.qmd").write_text(FIRST, encoding="utf-8")
    (root / "second.qmd").write_text(SECOND, encoding="utf-8")


if __name__ == "__main__":
    main()
