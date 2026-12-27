#!/usr/bin/env python3
"""Write the site that the selftest runs the action on: `make_fixture.py <dir>`.

One handout fits its page, and one has a line that the right edge cuts off.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "check-common" / "tests"))
from pdf_fixture import write_pdf  # noqa: E402

site = Path(sys.argv[1])
site.mkdir(parents=True)
fits = "BT /F1 11 Tf 72 700 Td (a line that fits) Tj ET"
too_long = f"BT /F1 11 Tf 72 600 Td ({'a line that is too long ' * 8}) Tj ET"
write_pdf(site / "fits-handout.pdf", [[fits]])
write_pdf(site / "cut-off-handout.pdf", [[fits], [fits, too_long]])
