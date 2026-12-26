"""Run yamllint, with each problem that it reports on one line.

A problem can quote a key of the file, and a key can hold a line break. The
text after the break would then start a line of the log, where GitHub Actions
could run it as a workflow command (gha#2930).
"""

from yamllint.cli import run
from yamllint.linter import LintProblem

_create = LintProblem.__init__


def _create_on_one_line(self, *args, **kwargs):
    """Create the problem, then write each line break in its text as `\\n`."""
    _create(self, *args, **kwargs)
    self.desc = self.desc.replace("\r", "\\r").replace("\n", "\\n")


if __name__ == "__main__":
    LintProblem.__init__ = _create_on_one_line
    run()
