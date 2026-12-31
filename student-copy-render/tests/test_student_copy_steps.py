"""Tests of student_copy_steps.py: the lines it writes, run under bash with a stub quarto."""

import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

SCRIPT = Path(__file__).resolve().parent.parent / "student_copy_steps.py"
ACTION = SCRIPT.parents[1] / ".github/actions/student-copy-render/action.yml"
FRAGMENTS = ["exercises/logic/_exr-a.qmd", "exercises/logic/_exr-b.qmd", "exercises/sets/_exr-c.qmd"]


def write_steps(cwd: Path, **env: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, str(SCRIPT)], env={"PATH": os.environ["PATH"], **env},
                          cwd=cwd, capture_output=True, text=True, check=False)


def steps(cwd: Path, **env: str) -> list[str]:
    result = write_steps(cwd, SC_CHECK="python3 tools/check.py", **env)
    assert result.returncode == 0, result.stderr
    lines = result.stdout.splitlines()
    assert "renv.lock" in lines[0]  # its own tests are in test_renv_line.py
    return lines[1:]


@pytest.fixture
def checkout(tmp_path: Path) -> Path:
    for name in [*FRAGMENTS, "Homework/hw1.qmd"]:
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text("x\n")
    quarto = tmp_path / "bin" / "quarto"
    quarto.parent.mkdir()
    quarto.write_text('#!/bin/sh\nprintf "%s\\n" "$*" >> "$QUARTO_LOG"\n')
    quarto.chmod(quarto.stat().st_mode | stat.S_IEXEC)
    return tmp_path


def run_line(checkout: Path, line: str) -> tuple[int, list[str]]:
    log = checkout / "quarto.log"
    log.unlink(missing_ok=True)
    env = {"PATH": f"{checkout / 'bin'}:{os.environ['PATH']}", "QUARTO_LOG": str(log), "LC_ALL": "C"}
    rc = subprocess.run(["bash", "-c", line], cwd=checkout, env=env, check=False).returncode
    return rc, log.read_text().splitlines() if log.exists() else []


def test_all_writes_both_profiles_fragments_and_check(checkout: Path) -> None:
    lines = steps(checkout)
    assert lines[:2] == ["quarto render", "quarto render --profile solution"]
    assert lines[3] == "python3 tools/check.py" and len(lines) == 4
    rc, calls = run_line(checkout, lines[2])
    assert rc == 0 and calls[0] == f"render {FRAGMENTS[0]} --to html"  # the first alone
    assert sorted(calls) == [f"render {f} --to html" for f in FRAGMENTS]  # too few to batch


def test_lists_render_only_what_they_name(checkout: Path) -> None:
    # Spaces, a quote, CRLF endings and a blank line: each nonblank line is one name.
    (checkout / "my docs.txt").write_text("Homework/my hw.qmd\r\nHomework/hw1.qmd\r\n")
    (checkout / "frags.txt").write_text(f"{FRAGMENTS[2]}\r\n\r\nexercises/it's.qmd\r\n")
    lines = steps(checkout, SC_DOCUMENTS="my docs.txt", SC_FRAGMENTS="frags.txt")
    assert run_line(checkout, lines[0]) == (0, ["render Homework/my hw.qmd", "render Homework/hw1.qmd"])
    assert run_line(checkout, lines[1]) == (0, [f"render Homework/{n} --profile solution" for n in ("my hw.qmd", "hw1.qmd")])
    assert run_line(checkout, lines[2]) == (0, [f"render {FRAGMENTS[2]} --to html", "render exercises/it's.qmd --to html"])


def test_empty_lists_render_nothing(checkout: Path) -> None:
    (checkout / "none.txt").write_text("")
    for line in steps(checkout, SC_DOCUMENTS="none.txt", SC_FRAGMENTS="none.txt")[:3]:
        assert run_line(checkout, line) == (0, [])


def test_failures_fail_the_line(checkout: Path) -> None:
    # A glob that matches nothing is a mistake, not a pass.
    assert run_line(checkout, steps(checkout, SC_FRAGMENT_GLOB="nowhere/*.qmd")[2])[0] != 0
    (checkout / "bin" / "quarto").write_text('#!/bin/sh\nprintf "%s\\n" "$*" >> "$QUARTO_LOG"; exit 3\n')
    assert run_line(checkout, steps(checkout)[2])[0] != 0
    # A listed name starting with - (even after a CR), or a missing list.
    (checkout / "dash.txt").write_text("a.qmd\n\r--output=/tmp/x\n")
    for name in ("dash.txt", "gone.txt"):
        for line in steps(checkout, SC_DOCUMENTS=name, SC_FRAGMENTS=name)[:3]:
            assert (r := run_line(checkout, line))[0] != 0 and r[1] == [], (name, line)


def test_a_question_that_fails_or_hangs_is_named(checkout: Path) -> None:
    # The stub's child keeps the output open after quarto exits, as a forked Python worker does.
    quarto = checkout / "bin" / "quarto"
    quarto.write_text('#!/bin/sh\ncase "$2" in *_exr-b*) sleep 300 & exit 3;; *_exr-c*) sleep 300 & wait;; esac\n')
    line = steps(checkout, SC_BATCH_SIZE="1", SC_FRAGMENT_MINUTES="1")[2]
    assert line.count("1m quarto") == 1
    env = {"PATH": f"{checkout / 'bin'}:{os.environ['PATH']}", "LC_ALL": "C"}
    result = subprocess.run(["bash", "-c", line.replace("1m quarto", "1s quarto")], cwd=checkout, env=env,
                            capture_output=True, text=True, check=False, timeout=60)
    assert result.returncode != 0
    assert f"::error::{FRAGMENTS[1]} failed to render (exit 3)." in result.stdout
    assert f"::error::{FRAGMENTS[2]} was stopped after 1 minutes." in result.stdout
    assert FRAGMENTS[0] not in result.stdout


@pytest.mark.parametrize("env, word", [
    ({"SC_CHECK": ""}, "check is required"), ({"SC_CHECK": "a\nb"}, "one line"),
    ({"SC_PARALLEL": "0"}, "parallel"), ({"SC_PARALLEL": "x"}, "parallel"), ({"SC_PARALLEL": "\u00b2"}, "parallel"), ({"SC_PARALLEL": "10000"}, "1 to 9999"),
    ({"SC_FRAGMENT_MINUTES": "0"}, "fragment-minutes"), ({"SC_FRAGMENT_MINUTES": "2.5"}, "fragment-minutes"),
    ({"SC_BATCH_SIZE": "0"}, "batch-size"), ({"SC_BATCH_SIZE": "-2"}, "batch-size"),
    ({"SC_DOCUMENTS": "/etc/list"}, "relative path"), ({"SC_FRAGMENTS": "../list"}, "relative path"),
    ({"SC_FRAGMENT_GLOB": "a;rm -rf b"}, "fragment-glob"), ({"SC_FRAGMENT_GLOB": "../../*"}, "fragment-glob"),
    ({"SC_FRAGMENT_GLOB": "-la"}, "fragment-glob"), ({"SC_FRAGMENTS": "-n"}, "relative path"), ({"SC_DOCUMENTS": ""}, "relative path"),
    ({"SC_CHECK": "a\rb"}, "one line"), ({"SC_FRAGMENT_GLOB": "a%b;c"}, "a%25b"),
])
def test_bad_inputs_are_refused(tmp_path: Path, env: dict[str, str], word: str) -> None:
    result = write_steps(tmp_path, **{"SC_CHECK": "c", **env})
    assert result.returncode == 64 and word in result.stderr


def test_action_defaults_match_the_script() -> None:
    action = ACTION.read_text()
    source = SCRIPT.read_text()
    assert "default: exercises/*/_exr-*.qmd" in action
    assert '"SC_FRAGMENT_GLOB", "exercises/*/_exr-*.qmd"' in source
    assert "default: '4'" in action and '"SC_PARALLEL", "4"' in source
    assert "default: '20'" in action and '"SC_FRAGMENT_MINUTES", "20"' in source
    assert "default: '10'" in action and '"SC_BATCH_SIZE", "10"), "10")' in source


def failing_quarto(checkout: Path, word: str) -> None:
    """Make the stub quarto log each render, and fail the ones whose arguments hold `word`."""
    (checkout / "bin" / "quarto").write_text(
        f'#!/bin/sh\nprintf "%s\\n" "$*" >> "$QUARTO_LOG"\ncase "$*" in *{word}*) exit 3;; esac\n')


def test_parallel_reaches_xargs(checkout: Path) -> None:
    line = steps(checkout, SC_BATCH_SIZE="1", SC_PARALLEL="7")[2]
    assert " -P 7 " in line and " -P 4 " not in line
    assert sorted(run_line(checkout, line)[1]) == [f"render {f} --to html" for f in FRAGMENTS]


@pytest.mark.parametrize("fragment", FRAGMENTS)
def test_any_question_that_fails_fails_the_line(checkout: Path, fragment: str) -> None:
    # The first renders alone and the others through xargs, so each place can lose the failure.
    failing_quarto(checkout, fragment)
    for size in ("1", "10"):
        rc, calls = run_line(checkout, steps(checkout, SC_BATCH_SIZE=size, SC_PARALLEL="1")[2])
        assert rc != 0, size
        assert f"render {fragment} --to html" in calls, size


def test_batch_size_gives_each_render_several_questions(checkout: Path) -> None:
    # gha#2826: the first question still renders alone, then the rest go in batches, files before --to html.
    extra = [f"exercises/sets/_exr-{n}.qmd" for n in ("d", "e", "f")]
    for name in extra:
        (checkout / name).write_text("x\n")
    line = steps(checkout, SC_BATCH_SIZE="2", SC_PARALLEL="1")[2]
    rc, calls = run_line(checkout, line)
    assert rc == 0 and calls[0] == f"render {FRAGMENTS[0]} --to html"
    rest = sorted([*FRAGMENTS[1:], *extra])
    assert calls[1:] == [f"render {rest[0]} {rest[1]} --to html", f"render {rest[2]} {rest[3]} --to html",
                         f"render {rest[4]} --to html"]
    alone = steps(checkout, SC_BATCH_SIZE="1", SC_PARALLEL="1")[2]
    assert "render_batch" not in alone
    assert run_line(checkout, alone)[1] == [f"render {f} --to html" for f in (FRAGMENTS[0], *rest)]


@pytest.mark.parametrize("left, parallel, sizes", [
    (0, 4, []), (8, 4, [2] * 4), (3, 4, [1, 1, 1]), (9, 4, [3, 3, 3]), (40, 4, [10] * 4), (41, 4, [1, 10, 10, 10, 10]), (12, 1, [2, 10]),
])
def test_a_short_list_is_split_over_the_parallel_renders(checkout: Path, left: int, parallel: int, sizes: list[int]) -> None:
    names = [f"q{n}.qmd" for n in range(left + 1)]
    (checkout / "names.txt").write_text("".join(f"{n}\n" for n in names))
    line = steps(checkout, SC_FRAGMENTS="names.txt", SC_PARALLEL=str(parallel))[2]
    rc, calls = run_line(checkout, line)
    assert rc == 0 and calls[0] == "render q0.qmd --to html"
    assert sorted(call.count(".qmd") for call in calls[1:]) == sizes


def test_a_failed_batch_names_its_failing_question(checkout: Path) -> None:
    failing_quarto(checkout, "_exr-c")
    env = {"PATH": f"{checkout / 'bin'}:{os.environ['PATH']}", "QUARTO_LOG": str(checkout / "quarto.log"), "LC_ALL": "C"}
    result = subprocess.run(["bash", "-c", steps(checkout, SC_BATCH_SIZE="5", SC_PARALLEL="1")[2]], cwd=checkout, env=env,
                            capture_output=True, text=True, check=False)
    assert result.returncode != 0
    assert "A batch of 2 questions failed or ran out of time (exit 3)" in result.stdout
    assert f"::error::{FRAGMENTS[2]} failed to render (exit 3)." in result.stdout
    assert f"::error::{FRAGMENTS[1]}" not in result.stdout
    calls = (checkout / "quarto.log").read_text().splitlines()
    assert calls[1:] == [f"render {FRAGMENTS[1]} {FRAGMENTS[2]} --to html",
                         f"render {FRAGMENTS[1]} --to html", f"render {FRAGMENTS[2]} --to html"]


def test_a_batch_that_runs_out_of_time_passes_when_each_question_passes_alone(checkout: Path) -> None:
    (checkout / "bin" / "quarto").write_text('#!/bin/sh\nif [ "$#" -gt 4 ]; then sleep 300 & wait; fi\n')
    line = steps(checkout, SC_FRAGMENT_MINUTES="1", SC_PARALLEL="1")[2]
    env = {"PATH": f"{checkout / 'bin'}:{os.environ['PATH']}", "LC_ALL": "C"}
    result = subprocess.run(["bash", "-c", line.replace("1m quarto", "1s quarto")], cwd=checkout, env=env,
                            capture_output=True, text=True, check=False, timeout=60)
    assert "A batch of 2 questions failed or ran out of time (exit 124)" in result.stdout
    assert result.returncode == 0 and "::error::" not in result.stdout


def test_a_batch_that_hangs_names_its_question_within_two_limits(checkout: Path) -> None:
    # The batch has the limit of one question, so a stuck one is named after about two limits.
    (checkout / "bin" / "quarto").write_text('#!/bin/sh\ncase "$*" in *_exr-c*) sleep 300 & wait;; esac\n')
    line = steps(checkout, SC_FRAGMENT_MINUTES="1", SC_PARALLEL="1")[2]
    assert line.count("timeout -k 30 1m quarto render") == 2  # one question, and a batch
    env = {"PATH": f"{checkout / 'bin'}:{os.environ['PATH']}", "LC_ALL": "C"}
    result = subprocess.run(["bash", "-c", line.replace("1m quarto", "1s quarto")], cwd=checkout, env=env,
                            capture_output=True, text=True, check=False, timeout=60)
    assert result.returncode != 0
    assert "A batch of 2 questions failed or ran out of time (exit 124)" in result.stdout
    assert f"::error::{FRAGMENTS[2]} was stopped after 1 minutes." in result.stdout
    assert f"::error::{FRAGMENTS[1]}" not in result.stdout


def test_a_document_that_fails_fails_the_line(checkout: Path) -> None:
    (checkout / "docs.txt").write_text("Homework/hw1.qmd\nHomework/hw2.qmd\n")
    lines = steps(checkout, SC_DOCUMENTS="docs.txt")
    failing_quarto(checkout, "hw1")
    rc, calls = run_line(checkout, lines[0])
    assert rc != 0 and calls == ["render Homework/hw1.qmd", "render Homework/hw2.qmd"]  # the second still renders
    failing_quarto(checkout, "solution")
    assert run_line(checkout, lines[0])[0] == 0
    assert run_line(checkout, lines[1])[0] != 0


def test_all_documents_lines_run_under_bash(checkout: Path) -> None:
    lines = steps(checkout)
    assert run_line(checkout, lines[0]) == (0, ["render"])
    assert run_line(checkout, lines[1]) == (0, ["render --profile solution"])
    failing_quarto(checkout, "solution")
    assert run_line(checkout, lines[1])[0] != 0


def test_a_glob_match_with_a_space_is_one_argument(checkout: Path) -> None:
    # The stub writes one argument per line, since "$*" would hide a split name.
    (checkout / "bin" / "quarto").write_text('#!/bin/sh\nprintf "%s\\n" "$(printf "<%s>" "$@")" >> "$QUARTO_LOG"\n')
    for name in ("_exr-a one.qmd", "_exr-z two.qmd"):  # one that renders through xargs, one in another folder
        (checkout / "exercises/logic" / name).write_text("x\n")
    names = [*FRAGMENTS, "exercises/logic/_exr-a one.qmd", "exercises/logic/_exr-z two.qmd"]
    rc, calls = run_line(checkout, steps(checkout, SC_BATCH_SIZE="1")[2])
    assert rc == 0
    assert sorted(calls) == sorted(f"<render><{n}><--to><html>" for n in names)
    rc, calls = run_line(checkout, steps(checkout, SC_PARALLEL="1")[2])  # the same names, in two calls
    assert rc == 0 and len(calls) == 2
    rendered = [arg for call in calls for arg in call.strip("<>").split("><") if arg not in ("render", "--to", "html")]
    assert sorted(rendered) == sorted(names)


def test_a_first_match_with_a_space_is_one_argument(checkout: Path) -> None:
    (checkout / "bin" / "quarto").write_text('#!/bin/sh\nprintf "%s\\n" "$(printf "<%s>" "$@")" >> "$QUARTO_LOG"\n')
    (checkout / "exercises/logic/_exr- a.qmd").write_text("x\n")
    rc, calls = run_line(checkout, steps(checkout, SC_PARALLEL="1")[2])
    assert rc == 0 and calls[0] == "<render><exercises/logic/_exr- a.qmd><--to><html>"


def test_a_list_path_with_a_quote_is_read(checkout: Path) -> None:
    (checkout / "Ezra's docs.txt").write_text("Homework/hw1.qmd\n")
    lines = steps(checkout, SC_DOCUMENTS="Ezra's docs.txt", SC_FRAGMENTS="Ezra's docs.txt")
    assert run_line(checkout, lines[0]) == (0, ["render Homework/hw1.qmd"])
    assert run_line(checkout, lines[2]) == (0, ["render Homework/hw1.qmd --to html"])


def test_shell_syntax_in_a_listed_name_is_not_run(checkout: Path) -> None:
    names = ["$(touch pwned-a).qmd", "`touch pwned-b`.qmd", "a; touch pwned-c", "b & touch pwned-d",
             "c | touch pwned-e", "$HOME.qmd", 'd".qmd', "e\\f.qmd", "*.qmd"]
    (checkout / "names.txt").write_text("".join(f"{n}\n" for n in names))
    lines = steps(checkout, SC_DOCUMENTS="names.txt", SC_FRAGMENTS="names.txt", SC_PARALLEL="1")
    # printf, because sh's echo may read the backslash in one of the names.
    (checkout / "bin" / "quarto").write_text('#!/bin/sh\nprintf "%s\\n" "$*" >> "$QUARTO_LOG"\n')
    assert run_line(checkout, lines[0]) == (0, [f"render {n}" for n in names])
    assert run_line(checkout, lines[1]) == (0, [f"render {n} --profile solution" for n in names])
    rc, calls = run_line(checkout, lines[2])  # the first alone, the rest in one batch
    assert rc == 0 and calls == [f"render {names[0]} --to html", f"render {' '.join(names[1:])} --to html"]
    alone = steps(checkout, SC_DOCUMENTS="names.txt", SC_FRAGMENTS="names.txt", SC_BATCH_SIZE="1")[2]
    rc, calls = run_line(checkout, alone)
    assert rc == 0 and sorted(calls) == sorted(f"render {n} --to html" for n in names)
    assert not list(checkout.rglob("pwned*"))


def test_an_empty_list_says_so(checkout: Path) -> None:
    (checkout / "none.txt").write_text("\n")
    lines = steps(checkout, SC_DOCUMENTS="none.txt", SC_FRAGMENTS="none.txt")
    for line, words in zip(lines, ("No documents to render.", "No documents to render.", "No questions to render")):
        result = subprocess.run(["bash", "-c", line], cwd=checkout, capture_output=True, text=True, check=False)
        assert result.returncode == 0 and words in result.stdout


def test_a_refusal_stays_one_annotation() -> None:
    # A raw line end would end the ::error:: command and leave the rest of the message as plain log text.
    result = subprocess.run([sys.executable, "-c", "from fail import fail; fail('a\\r\\nb%c')"],
                            cwd=SCRIPT.parent, capture_output=True, text=True, check=False)
    assert result.returncode == 64
    assert result.stderr.splitlines() == ["::error::student-copy-render: a%0D%0Ab%25c"]


@pytest.mark.parametrize("check", [
    "printf '100%% done %s' x", "echo ::error::not mine", "echo trailing \\", "EOF_0123456789abcdef", "steps<<EOF",
])
def test_the_steps_output_survives_the_round_trip(checkout: Path, check: str) -> None:
    step = next(s for s in yaml.safe_load(ACTION.read_text())["runs"]["steps"] if s.get("id") == "build")
    output = checkout / "github_output"
    env = {"PATH": os.environ["PATH"], "SCRIPT": str(SCRIPT), "GITHUB_OUTPUT": str(output), "SC_CHECK": check}
    subprocess.run(["bash", "-c", step["run"]], cwd=checkout, env=env, check=True, capture_output=True)
    # Read the file as the runner does: `name<<delimiter`, then every line up to the delimiter.
    first, *rest = output.read_text().split("\n")
    name, delimiter = first.split("<<", 1)
    end = rest.index(delimiter)
    assert name == "steps" and rest[end + 1:] == [""]
    assert rest[:end] == write_steps(checkout, SC_CHECK=check).stdout.splitlines()
    assert rest[end - 1] == check
