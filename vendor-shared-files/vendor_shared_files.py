#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
"""Copy shared files from their home repositories into this one.

The files come from three places, all optional but at least one of them set:

- BUNDLES: names of lists in `bundles/`, one per line.
  Each list is a CSV that says which repository a file comes from and where it goes.
- DEST_FILES: `source=destination` pairs, one per line.
  A source is a path in SOURCE_REPO, or `owner/name:path` for a file of another repository.
  A pair whose source a bundle also lists changes that file's destination.
- SOURCE_PATHS with DEST_DIR: paths in SOURCE_REPO, all copied into one folder.

SKIP_FILES names bundle files to leave out, one source per line.

A file that its repository no longer has is reported by name, its copy here stays as it was,
and the other files still sync: one stale line must not stop every update (gha#3009).
Each file is pinned to the last commit that touched it, not to the repository's newest commit,
so the manifest changes only when a copied file does.
"""

from __future__ import annotations

import csv
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path, PurePosixPath
from typing import NamedTuple

BUNDLE_DIR = Path(__file__).resolve().parent / "bundles"


class Source(NamedTuple):
    """One file in one repository."""

    repo: str
    path: str

    def __str__(self) -> str:
        return f"{self.repo}:{self.path}"


def stop(message: str) -> None:
    """End the run on an input that cannot be read as one plan."""
    sys.exit(f"::error::{message}")


def lines(value: str) -> list[str]:
    return [line.strip() for line in value.splitlines() if line.strip()]


def parse_source(text: str, default_repo: str) -> Source:
    repo, colon, path = text.partition(":")
    if colon and repo.count("/") == 1:
        return Source(repo, path)
    if not default_repo:
        stop(f"'{text}' names no repository. Set source-repo, or start it with owner/name and a colon.")
    return Source(default_repo, text)


def read_bundle(name: str, bundle_dir: Path) -> dict[Source, str]:
    """The files of one list, each with its destination."""
    known = sorted(p.stem for p in bundle_dir.glob("*.csv"))
    if name not in known:
        stop(f"There is no bundle named '{name}'. The bundles are: {', '.join(known)}.")
    with (bundle_dir / f"{name}.csv").open(newline="", encoding="utf-8") as handle:
        return {Source(row["source_repo"], row["source_path"]): row["destination"] for row in csv.DictReader(handle)}


def refuse_unsafe(dest: str) -> None:
    """A shared list may not write outside the repository, or change what its workflows do."""
    parts = PurePosixPath(dest).parts
    if not parts or parts[0] in ("/", ".git") or ".." in parts or parts[:2] == (".github", "workflows"):
        stop(f"A bundle may not write to '{dest}'.")


def plan_files(env: dict[str, str], bundle_dir: Path) -> tuple[dict[Source, str], list[str]]:
    """Every file to copy with its destination, and the inputs that match nothing."""
    repo = env.get("SOURCE_REPO", "")
    bundles, pairs = lines(env.get("BUNDLES", "")), lines(env.get("DEST_FILES", ""))
    paths, folder = lines(env.get("SOURCE_PATHS", "")), env.get("DEST_DIR", "")
    if (paths or folder) and (bundles or pairs):
        stop("Set bundles or dest-files, or set source-paths with dest-dir, not both.")
    if not bundles and not pairs and not (paths and folder):
        stop("Set bundles or dest-files, or set both source-paths and dest-dir.")

    files: dict[Source, str] = {}
    for name in bundles:
        files.update(read_bundle(name, bundle_dir))
    for dest in files.values():
        refuse_unsafe(dest)

    problems = []
    for text in lines(env.get("SKIP_FILES", "")):
        if files.pop(parse_source(text, repo), None) is None:
            problems.append(f"skip-files names {text}, which no bundle here lists.")

    listed = set()
    for pair in pairs:
        source_text, equals, dest = pair.partition("=")
        if not equals:
            stop(f"dest-files line '{pair}' is not source=destination.")
        source = parse_source(source_text, repo)
        if source in listed:
            stop(f"dest-files lists {source} twice.")
        listed.add(source)
        files[source] = dest
    for path in paths:
        files[parse_source(path, repo)] = f"{folder}/{PurePosixPath(path).name}"

    taken: dict[str, Source] = {}
    for source, dest in files.items():
        if dest in taken:
            stop(f"Destination collision: {source} and {taken[dest]} both map to {dest}.")
        taken[dest] = source
    return files, problems


def gh(*args: str) -> bytes:
    """What `gh api` prints. A request that fails ends the run, with gh's own message."""
    return subprocess.run(["gh", "api", *args], check=True, stdout=subprocess.PIPE).stdout


def read_modes(repo: str, ref: str) -> dict[str, str]:
    """The mode of every file of a repository.

    The contents API gives a file's bytes only,
    so a script that is executable at its source would lose that here (mcsg#196).
    """
    tree = json.loads(gh(f"repos/{repo}/git/trees/{ref}?recursive=1"))
    if tree["truncated"]:
        stop(f"The tree of {repo}@{ref} is too large to list in one call.")
    return {entry["path"]: entry["mode"] for entry in tree["tree"] if entry["type"] == "blob"}


def copy_file(source: Source, ref: str, dest: str, mode: str) -> dict[str, str]:
    """Write one file, and return its manifest record."""
    commits = json.loads(gh(f"repos/{source.repo}/commits?sha={ref}&path={source.path}&per_page=1"))
    commit = commits[0]["sha"]
    content = gh("-H", "Accept: application/vnd.github.raw", f"repos/{source.repo}/contents/{source.path}?ref={commit}")
    target = Path(dest)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(content)
    target.chmod(0o755 if mode == "100755" else 0o644)
    server = os.environ.get("GITHUB_SERVER_URL", "https://github.com")
    return {
        "path": dest,
        "source_path": source.path,
        "commit": commit,
        # A consumer can check with no network that its copy was not edited by hand.
        "sha256": hashlib.sha256(content).hexdigest(),
        "source_url": f"{server}/{source.repo}/blob/{commit}/{source.path}",
    }


def old_records(manifest: Path) -> dict[str, dict[str, str]]:
    if not manifest.is_file():
        return {}
    return {record["path"]: record for record in json.loads(manifest.read_text(encoding="utf-8"))["files"]}


def main() -> None:
    env = dict(os.environ)
    files, problems = plan_files(env, BUNDLE_DIR)
    own_repo, own_ref = env.get("SOURCE_REPO", ""), env.get("SOURCE_REF") or "main"
    manifest = env.get("MANIFEST_PATH", "")
    previous = old_records(Path(manifest)) if manifest else {}

    repos = list(dict.fromkeys(source.repo for source in files))
    refs = {repo: own_ref if repo == own_repo else "main" for repo in repos}
    modes = {repo: read_modes(repo, refs[repo]) for repo in repos}

    # One source repository keeps the manifest's older form, so no caller gets a
    # pull request that only rewrites it. Several need the repository on each file.
    single = repos == [own_repo]
    records, written = [], []
    for source, dest in files.items():
        if source.path not in modes[source.repo]:
            problems.append(f"{source.repo} has no file {source.path} on {refs[source.repo]}, so {dest} was not updated.")
            if dest in previous:
                records.append(previous[dest])
            continue
        # A plain log line, not a ::notice::, which annotation-gate fails on.
        print(f"Copying {source}@{refs[source.repo]} to {dest}")
        record = copy_file(source, refs[source.repo], dest, modes[source.repo][source.path])
        if not single:
            record |= {"source_repo": source.repo, "source_ref": refs[source.repo]}
        records.append(record)
        written.append(dest)

    if manifest:
        head = {"source_repo": own_repo, "source_ref": own_ref} if single else {}
        Path(manifest).parent.mkdir(parents=True, exist_ok=True)
        text = json.dumps(head | {"files": records}, indent=2, ensure_ascii=False)
        Path(manifest).write_text(text + "\n", encoding="utf-8")
        written.append(manifest)

    server = env.get("GITHUB_SERVER_URL", "https://github.com")
    with open(env["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
        # Only what was written is staged, so a file at the repository root does
        # not stage the whole tree.
        print(f"paths={' '.join(written)}", file=output)
        print(f"sources={', '.join(repos)}", file=output)
        print(f"source-links={', '.join(f'[`{repo}`]({server}/{repo})' for repo in repos)}", file=output)
        print(f"problems={' '.join(problems)}", file=output)


if __name__ == "__main__":
    main()
