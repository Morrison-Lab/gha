"""Tests for check-links/quarto-as-plain-text.sh (gha#3136)."""

import os
import string
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "quarto-as-plain-text.sh"
SOURCE = "Zo\u00eb [a](b.qmd)\n\n    <!-- https://x.test/_y_ -->\n\t$\\href{https://x.test/z}{=}$\n"


def run(path, **env):
    return subprocess.run([SCRIPT, path], capture_output=True, env={**os.environ, **env})


def printed(path, content):
    path.write_bytes(content)
    proc = run(path)
    assert proc.returncode == 0, proc.stderr
    return proc.stdout


@pytest.mark.parametrize("name", ["a.md", "a.html", "qmd", "a.qmd.txt"])
def test_other_files_are_unchanged(tmp_path, name):
    assert printed(tmp_path / name, SOURCE.encode()) == SOURCE.encode()


@pytest.mark.parametrize("name", ["a.qmd", "a.Qmd", "a.Rmd", "a.rmd", "a b.qmd"])
def test_a_quarto_file_loses_its_markup_and_keeps_its_lines(tmp_path, name):
    out = printed(tmp_path / name, SOURCE.encode()).decode()
    assert out.splitlines() == [
        "Zo\u00eb " + r"\[a\]\(b\.qmd\)",
        "",
        r"\<\!\-\- https\:\/\/x\.test\/\_y\_ \-\-\>",
        r"\$\\href\{https\:\/\/x\.test\/z\}\{\=\}\$",
    ]


def test_every_ascii_mark_is_escaped(tmp_path):
    """These are the marks that CommonMark lets a backslash escape."""
    out = printed(tmp_path / "a.qmd", string.punctuation.encode()).decode()
    assert out == "".join("\\" + mark for mark in string.punctuation)


def test_a_curly_quote_is_not_escaped(tmp_path):
    """Markdown would print the backslash, right after the address."""
    page = tmp_path / "a.qmd"
    page.write_text("x\u201d", encoding="utf-8")
    assert run(page, LC_ALL="C.UTF-8").stdout.decode() == "x\u201d"


@pytest.mark.parametrize("name", ["a.md", "a.qmd"])
def test_a_file_that_is_not_utf8_prints_nothing(tmp_path, name):
    """lychee would report an error for it, and it skips the file on its own."""
    assert printed(tmp_path / name, b"caf\xe9 https://x.test/\n") == b""


@pytest.mark.parametrize("name", ["a.md", "a.qmd"])
def test_a_missing_file_is_an_error(tmp_path, name):
    proc = run(tmp_path / name)
    assert proc.returncode != 0
    assert b"No such file" in proc.stderr


def test_a_runner_without_iconv_still_reads_the_file(tmp_path):
    tools = tmp_path / "bin"
    tools.mkdir()
    for tool in ("cat", "sed"):
        (tools / tool).symlink_to(f"/bin/{tool}")
    page = tmp_path / "a.md"
    page.write_text(SOURCE, encoding="utf-8")
    assert run(page, PATH=str(tools)).stdout == SOURCE.encode()
