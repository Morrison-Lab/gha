"""check-diff-scoped.sh runs check-phi with the settings of the phi job in _selftest.yml (gha#3400).

A setting that differs lets a line pass before the push and fail in CI.
"""

import re
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

WORKFLOWS = Path(__file__).resolve().parents[2]
if (WORKFLOWS / ".restored-from-default-branch").exists():
    pytest.skip("workflows restored from the default branch", allow_module_level=True)


def wrapper_default(name):
    """The items of the default list that check-diff-scoped.sh passes for a variable."""
    script = (WORKFLOWS / "scripts" / "check-diff-scoped.sh").read_text(encoding="utf-8")
    found = re.findall(r"\"%s=\$\{%s:-([^}]*)\}\"" % (name, name), script)
    assert len(found) == 1, f"{name} has {len(found)} defaults in check-diff-scoped.sh"
    return set(found[0].split(","))


@pytest.mark.parametrize("variable, setting", [("PHI_DETECTORS", "detectors"), ("PHI_PATHS_IGNORE", "paths-ignore")])
def test_the_wrapper_and_ci_give_check_phi_the_same_list(variable, setting):
    jobs = yaml.safe_load((WORKFLOWS / "_selftest.yml").read_text(encoding="utf-8"))["jobs"]
    step = next(s for s in jobs["phi"]["steps"] if s.get("uses") == "./check-phi")
    assert wrapper_default(variable) == set(re.split(r"[,\s]+", step["with"][setting].strip()))
