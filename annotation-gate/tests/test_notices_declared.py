"""Every notice a gha action prints is allowed by the gate or declared as gating (gha#2232).

The gate fails a commit on any notice its allow list does not match, so a
notice for standing behavior that nobody listed turns every caller red.
"""

import csv
import re
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
DECLARED = "annotation-gate/gating-notices.csv"
# A printed command, or preview's annotate("notice", ...), whose message may span lines.
NOTICE = re.compile(r'''::notice(?: [^:\n]*)?::(.*)|annotate\(\s*"notice",\s*((?:f?"[^"\n]*"\s*)+|.*)''')
# What a shell, Python or JavaScript string fills in: $x, ${x}, $(x), ${{ x }}, {x}, %s.
VALUE = re.compile(r"\$\(\(.*?\)\)|\$\([^()]*\)|\$\{\{.*?\}\}|\$?\{[^{}]*\}|\$\w+|%s")
REMEDY = (
    "The annotation gate fails a caller's commit on this notice. If it is routine, print a plain "
    "log line, without '::notice::'. If it is standing policy that a reader should still see, add a "
    f"pattern to default-allow in annotation-gate/action.yml. If it should gate, add a row to {DECLARED}."
)


def reusable(path):
    # PyYAML reads the key `on` as true.
    return "workflow_call" in (yaml.safe_load(path.read_text(encoding="utf-8")).get(True) or {})


def sources():
    """The files whose output a caller can see: actions, reusable workflows, and their scripts."""
    listed = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, text=True, check=True).stdout
    for name in listed.split("\0"):
        path = ROOT / name
        if not re.search(r"\.(ya?ml|sh|py|R|m?js)$", name) or re.search(r"(^|/)(tests|examples|website)/", name):
            continue
        if path.parent == ROOT / ".github/workflows" and not reusable(path):
            continue
        yield name, path


def notices():
    """``(file, line number, source line, message)`` for each notice a file prints."""
    for name, path in sources():
        text = path.read_text(encoding="utf-8")
        for found in NOTICE.finditer(text):
            start = text.rfind("\n", 0, found.start()) + 1
            line = (text[start:found.end()] + text[found.end():].split("\n", 1)[0]).rstrip()
            # A comment, or prose that quotes the bare command in backticks, prints nothing.
            if line.lstrip().startswith("#") or re.search(r"`::notice[^`]*::`", line):
                continue
            message = re.sub(r'"\s+f?"', "", found.group(1) or found.group(2) or "")
            message = VALUE.sub("1", re.sub(r'^f?"', "", message)).rstrip("\"';), \n")
            yield name, text.count("\n", 0, start) + 1, line, message


FOUND = list(notices())


def allowed():
    action = yaml.safe_load((ROOT / "annotation-gate/action.yml").read_text(encoding="utf-8"))
    return [re.compile(p, re.I) for p in action["inputs"]["default-allow"]["default"].splitlines() if p]


def declared():
    with (ROOT / DECLARED).open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def matches(pattern, message):
    # Trimming a line's closing quote may take a bracket or a period of the message with it.
    return any(pattern.search(message + end) for end in ("", ")", ".", ")."))


def test_notices_are_found():
    names = {name for name, *_ in FOUND}
    assert {"check-accessibility/action.yml", ".github/workflows/claude.yml",
            ".github/workflows/scripts/dispatch-review.sh", "preview/prune-unchanged-pages.py"} <= names


@pytest.mark.parametrize("name,number,line,message", FOUND, ids=[f"{n}:{i}" for n, i, *_ in FOUND])
def test_notice_is_allowed_or_declared(name, number, line, message):
    is_allowed = any(matches(p, message) for p in allowed())
    is_declared = any(row["file"] == name and row["message"] in line for row in declared())
    assert is_allowed or is_declared, f"{name}:{number}: {message}\n{REMEDY}"


def test_opencode_retry_warnings_are_allowed():
    text = (ROOT / ".github/workflows/opencode-code-review.yml").read_text(encoding="utf-8")
    # The usage-limit retry prints at `::$level::` (a notice, gha#2715) and the
    # network_error retry at `::warning::`; both must pass default-allow.
    retries = [VALUE.sub("1", m) for m in re.findall(r'::(?:warning|\$level)::(OpenCode attempt .*)"', text)]
    assert len(retries) == 2
    assert all(any(p.search(m) for p in allowed()) for m in retries), retries
    assert not any(p.search("OpenCode review failed after 3 attempts.") for p in allowed())


@pytest.mark.parametrize("row", declared(), ids=lambda row: f"{row['file']} {row['message']}")
def test_declared_notice_still_exists_and_gates(row):
    lines = [(line, message) for name, _, line, message in FOUND if name == row["file"] and row["message"] in line]
    assert lines, f"{DECLARED} names a notice that no longer exists"
    assert row["why"], f"{DECLARED} needs a reason"
    assert not any(matches(p, message) for p in allowed() for _, message in lines), "default-allow lets it through"
