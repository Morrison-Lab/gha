"""Every annotation escapes the file name it writes (gha#1931)."""

import ast
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "check-common"))
import diffscope  # noqa: E402

NAME = "a, b: 100%\r\n.qmd"
ESCAPED = "a%2C b%3A 100%25%0D%0A.qmd"

# A value written straight into `file=`: an f-string or template field, a shell
# or JavaScript variable, or a `%s` filled in after it.
FIELD_RE = re.compile(r"file=(?:\$?\{(?P<field>[^}]*)|\$\w|(?P<percent>%s))")
ESCAPE_RE = re.compile(r"escape_?property|\bproperty\b", re.IGNORECASE)
SUFFIXES = {".py", ".mjs", ".js", ".sh", ".R"}


def unescaped_lines(text):
    """The 1-based lines of a script that write an unescaped ``file=``."""
    lines = text.split("\n")
    bad = []
    for number, line in enumerate(lines, start=1):
        if "::" not in line and not re.search(r"""["'` ]file=""", line):
            continue
        for match in FIELD_RE.finditer(line):
            # A `%s` is filled in by an argument, up to a few lines later.
            where = ("\n".join(lines[number - 1:number + 4])
                     if match["percent"] else match["field"] or "")
            if not ESCAPE_RE.search(where):
                bad.append(number)
    return bad


def test_escape_property():
    assert diffscope.escape_property(NAME) == ESCAPED
    assert diffscope.escape_property(Path("a,b.qmd")) == "a%2Cb.qmd"


def test_javascript_twin_agrees():
    script = (f"import {{ escapeProperty }} from "
              f"{str(ROOT / 'check-common/annotations.mjs')!r};"
              f"process.stdout.write(escapeProperty({NAME!r}));")
    try:
        done = subprocess.run(["node", "--input-type=module", "-e", script],
                              capture_output=True, text=True, check=True)
    except FileNotFoundError:
        pytest.skip("node is not installed")
    assert done.stdout == ESCAPED


@pytest.mark.parametrize("line, bad", [
    ('print(f"::{level} file={rel},line={n}::{msg}")', [1]),
    ('print(f"::{level} file={diffscope.escape_property(rel)},line={n}::x")', []),
    ("console.log(`::error file=${f.path}::x`);", [1]),
    ('echo "::warning file=$path::x"', [1]),
    ('print("::error file=%s::x" % path)', [1]),
    ('print("::error file=%s::x"\n      % diffscope.escape_property(path))', []),
    ('print(message, file=sys.stderr)', []),
])
def test_unescaped_lines(line, bad):
    assert unescaped_lines(line) == bad


def test_every_script_escapes_the_file_it_annotates():
    listed = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True,
                            text=True, check=True).stdout.split("\n")
    scripts = [f for f in listed if Path(f).suffix in SUFFIXES
               and "tests" not in Path(f).parts and (ROOT / f).is_file()]
    assert len(scripts) > 100
    bad = [f"{name}:{n}" for name in scripts
           for n in unescaped_lines((ROOT / name).read_text(encoding="utf-8"))]
    assert not bad, "escape these with diffscope.escape_property: " + ", ".join(bad)


def test_every_script_that_escapes_imports_the_helper():
    listed = subprocess.run(["git", "grep", "-l", "diffscope.escape_property", "--", "*.py"],
                            cwd=ROOT, capture_output=True, text=True, check=True)
    names = [f for f in listed.stdout.split("\n") if f and "tests" not in Path(f).parts]
    assert len(names) > 90
    for name in names:
        tree = ast.parse((ROOT / name).read_text(encoding="utf-8"))
        assert any(isinstance(node, ast.Import) and node.names[0].name == "diffscope"
                   for node in tree.body), f"{name} does not import diffscope"
