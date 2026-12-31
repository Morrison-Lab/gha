# check-one-function-per-file: allow-multiple
"""Tests for run_student_qmd.py and render_alone.py: the three steps in one command.

What each step accepts and refuses is tested in test_student_qmd.py. These
cases cover which steps run, what each receives, and where the render happens.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

import run_student_qmd  # noqa: E402
from test_student_qmd import ANSWER_A, needs_quarto, project, student, write  # noqa: E402, F401

UNCHECKED = ("--check", "false")


def run(*extra: str) -> int:
    return run_student_qmd.main(["hw/*.qmd", "--output-dir", "out", *extra])


@pytest.fixture
def stub(project, monkeypatch, tmp_path_factory):  # noqa: F811
    """A quarto that logs its directory, then its arguments, and exits as told."""
    bin_dir = tmp_path_factory.mktemp("bin")
    log = bin_dir / "log"
    write(bin_dir / "quarto", f'#!/bin/sh\npwd >> "{log}"\nprintf "%s\\n" "$@" >> "{log}"\nexit "${{STUB_EXIT:-0}}"\n')
    (bin_dir / "quarto").chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}:{os.environ['PATH']}")
    return log


@needs_quarto
def test_a_good_source_is_written_checked_and_rendered(project, capfd):  # noqa: F811
    assert run() == 0
    assert ANSWER_A not in student(project).read_text()
    out, err = capfd.readouterr()
    assert "Checked 1 student .qmd file(s)" in out
    assert "Output created: hw1.html" in out + err
    assert not list((project / "out").glob("*.html"))  # it renders a copy, not the file it hands out


@needs_quarto
def test_a_file_the_check_refuses_is_not_rendered(project, capfd):  # noqa: F811
    source = project / "hw" / "hw1.qmd"
    source.write_text(source.read_text() + "\n::: {.solution}\nLeaked.\n:::\n")
    assert run() == 1
    out, err = capfd.readouterr()
    assert "::error::" in out and "Output created" not in out + err


@needs_quarto
def test_a_file_that_cannot_render_fails(project):  # noqa: F811
    write(project / "hw" / "hw2.qmd", "---\nformat: no-such-format\n---\n\nQ\n\n::: {.sol}\nA\n:::\n")
    assert run("--render", "false") == 0
    assert run() != 0


def test_each_file_renders_alone_outside_the_project(project, stub):  # noqa: F811
    write(project / "hw" / "hw2.qmd", "Q\n\n::: {.sol}\nA\n:::\n")
    assert run(*UNCHECKED, "--render-to", "pdf") == 0
    cwd, verb, *files, to, form = stub.read_text().splitlines()
    assert (verb, to, form) == ("render", "--to", "pdf")
    assert [Path(f).name for f in files] == ["hw1.qmd", "hw2.qmd"]
    homes = {Path(f).parent for f in files} | {Path(cwd)}
    assert len(homes) == 3
    assert not any(h.is_relative_to(project) for h in homes)


def test_a_failed_render_fails_with_its_exit_code(stub, monkeypatch):
    monkeypatch.setenv("STUB_EXIT", "3")
    assert run(*UNCHECKED) == 3


def test_a_failed_write_stops_there(project, stub):  # noqa: F811
    (project / "hw" / "hw1.qmd").write_text("::: {.sol}\nnever closed\n")
    assert run() == 1  # the check would call the stub's pandoc
    assert not stub.exists()


def test_render_false_renders_nothing(stub):
    assert run(*UNCHECKED, "--render", "false") == 0
    assert not stub.exists()


@needs_quarto
def test_shared_options_reach_both_scripts(project):  # noqa: F811
    # Either script alone would fail here: the check compares against the source with the key removed.
    source = project / "hw" / "hw1.qmd"
    source.write_text(source.read_text().replace("format: html", "format: html\ncanvas: secret"))
    assert run("--drop-front-matter-keys", "canvas other", "--render", "false") == 0
    assert "canvas" not in student(project).read_text()


@needs_quarto
def test_require_answers_reaches_the_check(project):  # noqa: F811
    write(project / "hw" / "hw2.qmd", "No answers here.\n")
    assert run("--render", "false") == 1
    assert run("--render", "false", "--require-answers", "false") == 0


def test_the_index_options_reach_the_writer(project):  # noqa: F811
    assert run(*UNCHECKED, "--render", "false", "--index-title", "All files", "--index-back-href", "../up.html") == 0
    page = (project / "out" / "index.html").read_text()
    assert "All files" in page and "../up.html" in page


def test_bad_options_are_refused(project, capsys):  # noqa: F811
    assert run("--check", "maybe") == 1
    assert "::error::" in capsys.readouterr().out
    with pytest.raises(SystemExit) as stop:
        run("--no-such-option", "x")
    assert stop.value.code == 2
    assert not (project / "out").exists()


def test_a_missing_quarto_is_named(project, tmp_path):  # noqa: F811
    files = write(tmp_path / "files.txt", "hw/hw1.qmd\n")
    result = subprocess.run([sys.executable, str(HERE.parent / "render_alone.py"), "--list-file", str(files)],
                            env={"PATH": str(tmp_path)}, capture_output=True, text=True, check=False)
    assert result.returncode == 1 and "quarto is not on PATH" in result.stdout
