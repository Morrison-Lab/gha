#!/usr/bin/env python3
"""Fail when a selftest's `paths:` filter misses a file that its jobs read.

A `_selftest*.yml` file with `paths:` under `pull_request` runs only on the pull
requests that change one of those paths (gha#1863).  A file missing from the
filter would skip the tests of the very change that breaks it, with nothing red.

The audit follows each local action (`uses: ./name`) and each repository file
that a job names by its path.  It then does the same inside each script and
action file it reaches, but not inside a workflow or a data file.  It also fails
a filter that could hide a run on `main`, that excludes paths, or that names a
path no file has.

It finds a path with a `/` in it, from the root or from the folder of the file
that names it, a directory named with `../`, a directory that a job names with a
final `/`, a pathlib join such as `ROOT / "preview" / "action.yml"` or
`workflows / "preview.yml"`, and a module that a Python script imports.
A job in which it finds nothing fails.
It does not find a file named without a `/`, any other directory, a glob, a
name built at run time, or a local action that another action calls.
A reviewer reads a new job for those.

Usage:
    python3 audit_selftest_paths.py [--root DIR]

Exit codes: 0 every filter is complete, 1 a finding, 2 nothing to read.
"""

from __future__ import annotations

import argparse
import ast
import pathlib
import posixpath
import re
import subprocess
import sys
from collections.abc import Iterator

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[3] / "check-common"))

import diffscope  # noqa: E402
from workflow_discovery import (  # noqa: E402
    Discovery, Unparsable, iter_steps, load_workflow, require_workflows, skip_if_restored)

LABEL = "audit-selftest-paths"
READ_SUFFIXES = {".sh", ".py", ".R", ".js", ".mjs"}
TOKEN = re.compile(r"[\w./-]*/[\w./-]+")
JOIN = re.compile(r"""["']\s*/\s*["']""")
# `workflows / "preview.yml"`, where a variable holds the folder `.github/workflows`.
WORKFLOW_NAME = re.compile(r"""\w\s*/\s*["']([\w-]+\.yml)["']""")
COMMENT_LINE = re.compile(r"^\s*#.*$", re.M)
# `$here/a.sh`, `${here}/a.sh` and `${{ github.action_path }}/a.sh` all name a.sh beside the file.
VARIABLE = re.compile(r"\$(?:\{\{[^}]*\}\}|\{\w+\}|\w+)")


def tracked_files(root: pathlib.Path) -> set[str]:
    """Return every file git tracks, as a path from the root."""
    out = subprocess.run(["git", "-C", str(root), "ls-files", "-z"], check=True, capture_output=True, text=True)
    return {name for name in out.stdout.split("\0") if name}


def named_files(text: str, folder: str, files: set[str], from_job: bool = False) -> set[str]:
    """Return the tracked files that `text`, read from `folder`, names.

    A directory named with `../` stands for the files directly in it, since a
    script that is handed the directory can call any of them.  So does one that a
    job names with a final `/`, as in `pytest preview/tests/`.
    """
    found = set()
    plain = VARIABLE.sub("", JOIN.sub("/", COMMENT_LINE.sub("", text)))
    for token in TOKEN.findall(plain):
        relative = token.lstrip("/")
        # `$pkg/README.md` is a file of some package, not the one at the root.
        for base in {"", folder} if "/" in relative else {folder}:
            path = posixpath.normpath(posixpath.join(base, relative))
            if path in files:
                found.add(path)
            elif relative.startswith("../") or (from_job and relative.endswith("/")):
                found.update(name for name in files if posixpath.dirname(name) == path)
    found.update(files & {f".github/workflows/{name}" for name in WORKFLOW_NAME.findall(text)})
    return found


def imported_files(text: str, files: set[str]) -> set[str]:
    """Return the tracked modules that a Python script imports, wherever they are."""
    modules = set()
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, ast.Import):
            modules.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            # `from per_file import render_page` can name a module on either side.
            modules.update([node.module or "", *(f"{node.module or ''}.{alias.name}" for alias in node.names)])
    ends = tuple("/" + module.strip(".").replace(".", "/") + ".py" for module in modules)
    return {name for name in files if f"/{name}".endswith(ends)}


def action_files(uses: str, files: set[str]) -> set[str]:
    """Return the files of a local action, without its own tests."""
    folder = posixpath.normpath(uses)
    return {name for name in files if name.startswith(folder + "/") and not name.startswith(folder + "/tests/")}


def is_read_further(name: str) -> bool:
    """Tell whether the audit follows the names inside this file."""
    return posixpath.basename(name) in {"action.yml", "action.yaml"} or pathlib.PurePosixPath(name).suffix in READ_SUFFIXES


def strings(value: object) -> Iterator[str]:
    """Yield every string inside a parsed YAML value."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, (dict, list)):
        for item in value.values() if isinstance(value, dict) else value:
            yield from strings(item)


def files_read(root: pathlib.Path, path: pathlib.Path, doc: dict, files: set[str]) -> dict[str, str]:
    """Map each file the workflow's jobs read to the first job that reads it."""
    readers: dict[str, str] = {}
    for job, details in doc["jobs"].items():
        for name in named_files("\n".join(strings(details)), "", files, from_job=True):
            readers.setdefault(name, job)
    for job, _, step in iter_steps(path, doc):
        uses = str(step.get("uses", ""))
        for name in action_files(uses, files) if uses.startswith("./") else set():
            readers.setdefault(name, job)
    waiting = list(readers)
    while waiting:
        name = waiting.pop()
        if not is_read_further(name):
            continue
        text = (root / name).read_text(encoding="utf-8")
        named = named_files(text, posixpath.dirname(name), files)
        if name.endswith(".py"):
            named |= imported_files(text, files)
        for more in named - set(readers):
            readers[more] = readers[name]
            waiting.append(more)
    return readers


def shape_findings(triggers: dict, paths: list[str], files: set[str]) -> list[str]:
    """Return what is wrong with the triggers themselves."""
    found = []
    push = triggers.get("push")
    if push != {"branches": ["main"]}:
        found.append("every push to main must run it, so `push:` must hold `branches: [main]` and nothing else")
    for pattern in paths:
        if pattern.startswith("!"):
            found.append(f"`{pattern}` excludes files, which this audit does not check; name only what to include")
        elif not any(diffscope.glob_to_regex(pattern).match(name) for name in files):
            found.append(f"`{pattern}` matches no file in the repository")
    return found


def audit(root: pathlib.Path, path: pathlib.Path, doc: dict, files: set[str]) -> tuple[list[str], int]:
    """Return the findings in one filtered selftest, and how many files its jobs read."""
    triggers = doc[True]
    where = path.relative_to(root)
    if "paths-ignore" in triggers["pull_request"]:
        return [f"::error file={diffscope.escape_property(where)}::{path.name}: "
                "this audit cannot check `paths-ignore:`; use `paths:` (gha#1863)."], 0
    paths = triggers["pull_request"]["paths"]
    readers = files_read(root, path, doc, files)
    readers.setdefault(where.as_posix(), "the workflow itself")
    filters = [diffscope.glob_to_regex(pattern) for pattern in paths]
    messages = shape_findings(triggers, paths, files)
    messages += [
        f"the audit finds no file that {job} reads, so it cannot check the filter for that job"
        for job, details in doc["jobs"].items()
        if not files_read(root, path, {**doc, "jobs": {job: details}}, files)
    ]
    messages += [
        f"`paths:` does not cover {name}, which {readers[name]} reads, so a pull request that changes it skips these jobs"
        for name in sorted(readers)
        if not any(regex.match(name) for regex in filters)
    ]
    return [
        f"::error file={diffscope.escape_property(where)}::{path.name}: {message} (gha#1863)."
        for message in messages
    ], len(readers)


def is_filtered(doc: dict) -> bool:
    """Tell whether a pull request can skip this workflow because of its paths."""
    triggers = doc.get(True)  # YAML 1.1 reads the key `on` as true
    pull_request = triggers.get("pull_request") if isinstance(triggers, dict) else None
    return isinstance(pull_request, dict) and not {"paths", "paths-ignore"}.isdisjoint(pull_request)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", default=".", type=pathlib.Path)
    root = parser.parse_args(argv).root
    workflows = root / ".github" / "workflows"
    if skip_if_restored(workflows, LABEL):
        return 0

    findings, examined = [], []
    try:
        files = tracked_files(root)
        for path in require_workflows(workflows):
            if not path.name.startswith("_selftest"):
                continue
            doc = load_workflow(path)
            if is_filtered(doc):
                found, count = audit(root, path, doc, files)
                findings += found
                examined.append(f"{path.name} ({count} files read)")
    except (Discovery, Unparsable) as exc:
        print(f"::error::{LABEL}: {exc}", file=sys.stderr)
        return 2
    # None means that the walk is wrong, not that every filter is complete.
    if not examined:
        print(f"::error::{LABEL}: no selftest with a paths filter found", file=sys.stderr)
        return 2
    if findings:
        print("\n".join(findings))
    print(f"{LABEL}: read {', '.join(examined)}; {len(findings)} finding(s).")
    return 1 if findings else 0


if __name__ == "__main__":
    raise SystemExit(main())
