"""Tests of check-csv-width.py: what a finding is, the scope, and the defaults."""

import importlib.util
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

DIR = Path(__file__).resolve().parent.parent
SCRIPT = DIR / "check-csv-width.py"
_spec = importlib.util.spec_from_file_location("check_csv_width", SCRIPT)
assert _spec is not None and _spec.loader is not None
ccw = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ccw)

GOOD = "a,b\n1,2\n"
BAD = "a,b\n1,2,3\n"


def lines(tmp_path: Path, text: str) -> list[int]:
    path = tmp_path / "x.csv"
    path.write_bytes(text.encode("utf-8"))
    return [f.line for f in ccw.scan_file(path)]


@pytest.mark.parametrize("text, expected", [
    ("a,b,c,d\n1,2,3,4\n1,2,3,x, y\n", [3]),       # the lds row: an unquoted comma in the last field
    ("a,b,c\n1,2\n", [2]),                         # too narrow
    ("a,b\r\n1,2\r\n1,2,3\r\n", [3]),              # CRLF
    ("a,b\n\n1,2,3\n", [3]),                       # after a blank row
    ('a,b\n"1\n2",x\n1\n', [4]),                   # the line in the file, past a field of two lines
    ('a,b\n"1\n2",x,y\n', [2]),                    # the first line of a row of two
    ('a,b\n1,"2\n3,4\n', [2]),                     # a quote that never closes
    ('a,b\n1,"2"x\n3,4,5\n', [2]),                 # text after a closing quote
    ("a\n1,5\n", [2]),
    ("\n\na,b\n1\n", [4]),                         # the header is the first row that is not blank
    ("a,b\n1,2,\n", [2]),                          # a trailing comma is a field
])
def test_a_row_of_another_width_is_found(tmp_path: Path, text: str, expected: list[int]) -> None:
    assert lines(tmp_path, text) == expected


@pytest.mark.parametrize("text", [
    GOOD, "", "\n", "a,b\n", "a,b\n1,2",
    'a,b\n"1, 2",3\n',                             # a quoted comma
    'a,b\n"say ""hi"", then go",3\n',              # quotes and a comma inside a field
    'a,b\n"1\n2",3\n',                             # a line end inside a field
    "a,b\n1,\n,2\n,\n",                            # empty fields
    "a,b\n1,2\n\n3,4\n\n",                         # blank rows
    "  \na,b\n1,2\n   \n\t\n3,4\n",                 # rows of only spaces or a tab
    "a,b\n1,it's 5\" wide\n",                      # a quote in an unquoted field is text
    '\ufeff"a, x",b\n1,2\n',                       # Excel's byte order mark before a quoted header
    "a,b\n1," + "x" * 200_000 + "\n",              # a field over the csv module's own limit
])
def test_a_rectangular_file_passes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, text: str) -> None:
    ccw.csv.field_size_limit(2**31 - 1)            # as main() sets it
    assert lines(tmp_path, text) == []


def test_the_message_names_the_row_and_both_counts(tmp_path: Path) -> None:
    (tmp_path / "x.csv").write_text("a,b\n1,2\n1\n")
    assert "Row 3 has 1 field, and the header has 2." in ccw.scan_file(tmp_path / "x.csv")[0].message


# -- main() in throwaway repositories ------------------------------------------


def git(cwd: Path, *args: str) -> None:
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],  # phi-allow
                   cwd=cwd, check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """A repository whose first commit holds one good file and one malformed one."""
    git(tmp_path, "init", "-q", "-b", "main")
    (tmp_path / "data").mkdir()
    (tmp_path / "data/good.csv").write_text(GOOD)
    (tmp_path / "data/old.csv").write_text(BAD)
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-q", "-m", "base")
    return tmp_path


def run(cwd: Path, **env: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, str(SCRIPT)], cwd=cwd, capture_output=True, text=True, check=False,
                          env={"PATH": os.environ["PATH"], **{f"CSVW_{k}": v for k, v in env.items()}})


def commit(repo: Path, name: str, text: str) -> None:
    (repo / name).parent.mkdir(parents=True, exist_ok=True)
    (repo / name).write_text(text)
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "change")


def test_an_untouched_malformed_file_is_left_alone(repo: Path) -> None:
    commit(repo, "data/good.csv", GOOD + "3,4\n")
    result = run(repo, BASE_REF="HEAD^1")
    assert result.returncode == 0 and "Read 1 CSV file(s)" in result.stdout


@pytest.mark.parametrize("name, text", [
    ("data/good.csv", BAD),                        # edited
    ("data/new, file.csv", BAD),                   # added, with a name to escape
    ("deep/er/NEW.CSV", BAD),
    ("data/good.csv", "a,b,c\n1,2\n"),             # only the header edited: an old row is now too narrow
])
def test_a_changed_malformed_file_fails(repo: Path, name: str, text: str) -> None:
    commit(repo, name, text)
    result = run(repo, BASE_REF="HEAD^1", GLOBS="*.csv *.CSV")
    assert result.returncode == 1
    assert f"::error file={name.replace(',', '%2C')},line=2::" in result.stdout


def test_a_moved_malformed_file_is_checked_and_a_deleted_one_is_not(repo: Path) -> None:
    git(repo, "mv", "data/old.csv", "data/moved.csv")
    git(repo, "rm", "-q", "data/good.csv")
    git(repo, "commit", "-q", "-m", "move")
    result = run(repo, BASE_REF="HEAD^1")
    assert result.returncode == 1 and "file=data/moved.csv" in result.stdout
    assert "Read 1 CSV file(s)" in result.stdout


def test_the_diff_starts_at_the_merge_base(repo: Path) -> None:
    # A malformed file that landed on main after the branch started is not this branch's change.
    git(repo, "switch", "-q", "-c", "topic")
    commit(repo, "data/good.csv", GOOD + "3,4\n")
    git(repo, "switch", "-q", "main")
    commit(repo, "data/other.csv", BAD)
    git(repo, "switch", "-q", "topic")
    assert run(repo, BASE_REF="main").returncode == 0


def test_no_base_or_an_unknown_one_skips(repo: Path) -> None:
    for base in ("", "no-such-ref"):
        result = run(repo, BASE_REF=base)
        assert result.returncode == 0 and "Skipping" in result.stdout
        assert ("::warning::" in result.stdout) == bool(base)


def test_whole_tree_and_the_other_inputs(repo: Path) -> None:
    assert run(repo, WHOLE_TREE="true").returncode == 1
    assert run(repo, WHOLE_TREE="true", GLOBS="data/good*").returncode == 0
    assert run(repo, WHOLE_TREE="true", PATHS_IGNORE="data/old.csv").returncode == 0
    warned = run(repo, WHOLE_TREE="true", FAIL="false")
    assert warned.returncode == 0 and "::warning file=data/old.csv,line=2::" in warned.stdout


def test_only_csv_files_are_read(repo: Path) -> None:
    # content-checks can pass one shared `globs` to every check.
    commit(repo, "page.qmd", "One, two.\n\nOne, two, three.\n")
    result = run(repo, WHOLE_TREE="true", GLOBS="*.qmd")
    assert result.returncode == 0 and "Read 0 CSV file(s)" in result.stdout


def test_a_symlink_is_not_followed(repo: Path) -> None:
    (repo / "link.csv").symlink_to("data/old.csv")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "link")
    assert run(repo, BASE_REF="HEAD^1").returncode == 0


def test_a_long_run_of_findings_is_cut_and_counted(repo: Path) -> None:
    commit(repo, "data/good.csv", "a,b\n" + "1\n" * 20)
    result = run(repo, BASE_REF="HEAD^1")
    assert result.stdout.count("::error") == ccw.MAX_PER_FILE
    assert "data/good.csv: 15 more row(s)" in result.stdout and "20 finding(s)" in result.stdout


def test_defaults_agree_across_script_action_and_workflow() -> None:
    action = (DIR / "action.yml").read_text()
    workflow = (DIR.parent / ".github/workflows/check-csv-width.yml").read_text()
    for text in (action, workflow):
        for name, value in (("globs", ccw.DEFAULT_GLOBS), ("fail", str(ccw._DEFAULT_FAIL).lower()),
                            ("whole-tree", "false"), ("paths-ignore", "")):
            found = re.search(rf"^( +){name}:\n(?:\1 +.*\n)*?\1 +default: *'?([^'\n]*)'?$", text, re.MULTILINE)
            assert found and found.group(2) == value, name
    for name in ("base-ref", "whole-tree", "globs", "paths-ignore", "fail"):
        assert f"CSVW_{name.upper().replace('-', '_')}: ${{{{ inputs.{name} }}}}" in action
