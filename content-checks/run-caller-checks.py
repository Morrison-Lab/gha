#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
"""Run, before a push, every check in this repository that a repository calls.

An agent that picks the checks to run by hand misses some (gha#2120, gha#2566),
so this script reads the list from the repository's own workflows. Run it from
a clone of the consumer repository, with a clone of gha beside it::

    python3 ../gha/content-checks/run-caller-checks.py

It reads each workflow that runs on ``pull_request``, finds its calls to
``Morrison-Lab/gha/.github/workflows/<name>.yml``, and runs

- the ``content-checks`` bundle, with the caller's config file;
- each standalone caller of a check that has the bundled shape (see
  ``run-content-checks.py``), with the caller's ``with:`` values;
- each caller of ``check-ai-tells``, which is an R script, when ``Rscript`` is
  on the PATH;
- in gha itself, each step that runs a local check on the pull request's own
  diff (gha#3440).

A check that reads other sites, such as check-term-links with its ``terms-from``
input, gets them as in CI: the script runs the step of the reusable workflow
that clones them, into a temporary folder (gha#3449). Without the network, or
with ``--no-fetch``, the check is listed as not run, because its answer without
those sites is wrong in both directions.

It then lists the calls it could not run, such as a link check that needs
lychee or a suite that installs packages, and the inputs it could not give a
check, so a short run never reads as a full one.

As in CI, the checks read the merge of the base and the branch, so a term or an
id that main gained since the branch point is seen. The script fetches the base,
merges it with the branch in a temporary worktree, and runs the checks there.
The callers and the config file are read from that merge too. Uncommitted
changes to tracked files are included, and a new file is included once it is
staged. A submodule is read as the checkout has it. ``--no-merge`` runs in the
checkout itself instead.

The checks are the ones in this clone of gha, not the ones at the tag the
callers pin, so pull this clone first.

Exit status: 0 when every check that ran passed, 1 when any failed, 2 on a
usage or config error, including a merge conflict with the base.
"""

from __future__ import annotations

import argparse
import contextlib
import importlib.util
import os
import re
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("run_content_checks", HERE / "run-content-checks.py")
assert _spec is not None and _spec.loader is not None
rcc = importlib.util.module_from_spec(_spec)
sys.modules["run_content_checks"] = rcc
_spec.loader.exec_module(rcc)

CALL_RE = re.compile(r"[\w.-]+/gha/\.github/workflows/([\w.-]+)\.ya?ml(?:@.*)?")
# gha runs its own checks as local steps. Most of those steps test a fixture; the
# ones that read the pull request's own diff say so in this ``base-ref`` value.
LOCAL_RE = re.compile(r"\./([\w.-]+)/?")
OWN_DIFF = "github.event_name == 'pull_request'"
# Inputs about the CI job itself: its runner and what it checks out.
CI_ONLY = {"runs-on", "python-version", "submodules", "submodule-paths"}
STEP_OUTPUT_RE = re.compile(r"\$\{\{ steps\.([\w-]+)\.outputs\.([\w-]+) \}\}")
INPUT_ENV_RE = re.compile(r"\$\{\{ inputs\.([\w-]+) \}\}")
SLUG_RE = re.compile(r"([^/:]+/[^/:]+?)(?:\.git)?/?")
SKIP_RE = re.compile(r"\bskipping the\b|\bcheck (?:was |is )?skipped\b|::Skipping ", re.IGNORECASE)
BUNDLE = "content-checks"
# Checks that only read files, as the bundled ones do, but are R scripts.
R_CHECKS = ("check-ai-tells",)
R_RUN_RE = re.compile(r'Rscript "\$GITHUB_ACTION_PATH/([\w.-]+\.R)"')
DEFAULT_CONFIG = ".github/content-checks.yml"
# A merge commit needs an author, and a fresh clone may have none configured.
IDENTITY = {f"GIT_{role}_{field}": "run-caller-checks"
            for role in ("AUTHOR", "COMMITTER") for field in ("NAME", "EMAIL")}


@dataclass
class Call:
    workflow: str  # the caller's file name
    name: str  # the gha workflow it calls, without .yml
    inputs: dict
    reason: str = ""  # why it cannot run here, when a tool is missing
    local: bool = False  # a step that runs the check itself, not its workflow


@dataclass
class Job:
    title: str
    check: object  # an rcc.Check
    values: dict[str, str]
    notes: list[str]  # what this run lacks that CI's has
    bundled: bool = False  # run by the content-checks bundle


def runs_on_pull_request(workflow: dict) -> bool:
    """Whether the workflow's triggers include ``pull_request``."""
    # YAML 1.1 reads the key ``on`` as the boolean True.
    triggers = workflow.get("on", workflow.get(True))
    if isinstance(triggers, str):
        return triggers == "pull_request"
    return "pull_request" in (triggers or ())


def find_calls(repo: Path) -> list[Call]:
    """Every call to a gha workflow from a ``pull_request`` workflow in ``repo``."""
    folder = repo / ".github" / "workflows"
    calls = []
    for path in sorted([*folder.glob("*.yml"), *folder.glob("*.yaml")]):
        workflow = yaml.safe_load(path.read_text(encoding="utf-8"))
        if not isinstance(workflow, dict) or not runs_on_pull_request(workflow):
            continue
        for job in (workflow.get("jobs") or {}).values():
            called = CALL_RE.fullmatch(str((job or {}).get("uses", "")).strip())
            if called:
                calls.append(Call(path.name, called.group(1), job.get("with") or {}))
            calls += local_calls(path.name, (job or {}).get("steps") or [])
    return calls


def local_calls(workflow: str, steps: list[dict]) -> list[Call]:
    """The steps that run one of this repository's own checks on the pull request's diff."""
    calls = []
    for step in steps:
        called = LOCAL_RE.fullmatch(str(step.get("uses", "")).strip())
        inputs = step.get("with") or {}
        if called and OWN_DIFF in str(inputs.get("base-ref", "")):
            calls.append(Call(workflow, called.group(1), inputs, local=True))
    return calls


def discover_r() -> dict:
    """The R checks, by name, read from their ``action.yml`` files."""
    checks = {}
    for name in R_CHECKS:
        folder = rcc.GHA_ROOT / name
        action = yaml.safe_load((folder / "action.yml").read_text(encoding="utf-8"))
        step = action["runs"]["steps"][-1]
        script = R_RUN_RE.fullmatch(str(step.get("run", "")).strip())
        inputs = {var: rcc.INPUT_RE.fullmatch(str(value).strip()) for var, value in step["env"].items()}
        if not script or not all(inputs.values()):
            raise rcc.ConfigError(f"{name}/action.yml: the last step is not a plain Rscript call")
        checks[name] = rcc.Check(name, folder / script.group(1), {var: m.group(1) for var, m in inputs.items()},
                                 {key: rcc.as_text(spec.get("default")) for key, spec in action["inputs"].items()})
    return checks


def computed_inputs(name: str) -> list[str]:
    """The check inputs that ``name``'s reusable workflow builds in an earlier step."""
    path = rcc.GHA_ROOT / ".github" / "workflows" / f"{name}.yml"
    if not path.exists():
        return []
    workflow = yaml.safe_load(path.read_text(encoding="utf-8"))
    steps = [step for job in workflow["jobs"].values() for step in job.get("steps") or []]
    return sorted({key for step in steps if f"/gha/{name}@" in str(step.get("uses", ""))
                   for key, value in (step.get("with") or {}).items() if "steps." in str(value)})


def repository_slug(repo: Path) -> str:
    """The ``owner/name`` of ``repo``'s origin, or an empty string."""
    if "origin" not in git(repo, "remote").split():
        return ""
    url = git(repo, "remote", "get-url", "origin")
    slug = SLUG_RE.fullmatch("/".join(re.split(r"[/:]", url.rstrip("/"))[-2:]))
    return slug.group(1) if slug else ""


@dataclass
class Sites:
    """What the step that clones other sites needs here."""

    slug: str  # the repository that the checks run on
    folder: Path  # where the clones go
    fetch: bool = True
    listing: bool = False  # --list plans the checks and clones nothing


def clone_step(name: str) -> tuple[dict, dict[str, str]]:
    """The step of ``name``'s workflow that clones other sites, and the check inputs it fills.

    The second value maps each check input to the step output that holds it.
    Both are empty when the workflow has no such step.
    """
    path = rcc.GHA_ROOT / ".github" / "workflows" / f"{name}.yml"
    if not path.exists():
        return {}, {}
    workflow = yaml.safe_load(path.read_text(encoding="utf-8"))
    steps = [step for job in workflow["jobs"].values() for step in job.get("steps") or []]
    cloning = next((step for step in steps if step.get("id") and " clone " in str(step.get("run", ""))), None)
    if cloning is None:
        return {}, {}
    filled = {}
    for step in steps:
        for key, value in (step.get("with") or {}).items():
            output = STEP_OUTPUT_RE.fullmatch(str(value))
            if output and output.group(1) == cloning["id"]:
                filled[key] = output.group(2)
    return cloning, filled


def step_environment(step: dict, call: Call, sites: Sites) -> dict[str, str]:
    """The environment that CI gives ``step``, with this call's inputs."""
    env = {**clean_environment(), "RUNNER_TEMP": str(sites.folder / call.name),
           "GITHUB_OUTPUT": str(sites.folder / f"{call.name}.out"),
           # A private site fails instead of asking for a password, in the terminal or in a window.
           "GIT_TERMINAL_PROMPT": "0", "GIT_ASKPASS": ""}
    for name, value in step["env"].items():
        given = INPUT_ENV_RE.fullmatch(str(value))
        if given:
            env[name] = rcc.as_text(call.inputs.get(given.group(1)))
        elif "github.repository" in str(value):
            env[name] = sites.slug
    if not env.setdefault("GH_TOKEN", ""):
        # An empty token in the address is refused even for a public site.
        env.update(GIT_CONFIG_COUNT="1", GIT_CONFIG_KEY_0="url.https://github.com/.insteadOf",
                   GIT_CONFIG_VALUE_0="https://x-access-token:@github.com/")
    return env


def has_defaults(step: dict) -> bool:
    """Whether the cloning step picks sites by the repository's name when its caller names none."""
    return any("github.repository" in str(value) for value in step["env"].values())


def site_inputs(step: dict, call: Call) -> list[str]:
    """What the caller gives each input that the cloning step reads, '' for one it leaves out."""
    read = filter(None, (INPUT_ENV_RE.fullmatch(str(value)) for value in step["env"].values()))
    return [rcc.as_text(call.inputs.get(match.group(1))) for match in read]


def last_error(output: str, token: str) -> str:
    """Git's last message in ``output``, without the token that an address may hold."""
    lines = [line.strip() for line in output.splitlines() if line.startswith(("fatal:", "error:"))]
    message = f" ({lines[-1]})" if lines else ""
    return message.replace(token, "***") if token else message


def clone_sites(call: Call, step: dict, filled: dict[str, str], sites: Sites) -> tuple[dict[str, str], str]:
    """Run the cloning step, and return the check inputs it fills, or why it could not."""
    env = step_environment(step, call, sites)
    if has_defaults(step) and not sites.slug and not all(site_inputs(step, call)):
        return {}, "can pick other sites by the repository's name, and there is no 'origin' remote"
    Path(env["RUNNER_TEMP"]).mkdir(exist_ok=True)
    Path(env["GITHUB_OUTPUT"]).write_text("", encoding="utf-8")
    run = subprocess.run(["bash", "-c", step["run"]], env=env, text=True, stdin=subprocess.DEVNULL,
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if run.returncode or "::warning" in run.stdout:
        return {}, "could not clone the other sites it reads" + last_error(run.stdout, env["GH_TOKEN"])
    lines = Path(env["GITHUB_OUTPUT"]).read_text(encoding="utf-8").splitlines()
    outputs = dict(line.split("=", 1) for line in lines)
    return {name: outputs[output] for name, output in filled.items()}, ""


def caller_config(call: Call, check) -> tuple[dict, list[str]]:
    """The call's inputs as a content-checks config, and a note for each it cannot give."""
    values: dict[str, str] = {}
    config: dict = {"checks": {call.name: values}}
    notes = []
    for name, value in call.inputs.items():
        if name in CI_ONLY or name in ("whole-tree", "base-ref"):
            continue
        if "${{" in str(value):
            notes.append(f"'{name}' holds an expression, and its default is used")
        elif name == "exempt-label" and "exempt" in check.defaults:
            config["exempt-labels"] = {call.name: rcc.as_text(value)}
        elif name in check.defaults and name not in rcc.RESERVED:
            values[name] = rcc.as_text(value)
        else:
            notes.append(f"'{name}' has no effect here")
    return config, notes


def plan_jobs(calls: list[Call], checks: dict, tree: Path, base_ref: str,
              event_inputs: dict[str, str], labels: list[str],
              sites: Sites) -> tuple[list[Job], list[Call]]:
    """The checks to run, and the calls that cannot run here."""
    r_checks = discover_r()
    jobs: list[Job] = []
    not_run: list[Call] = []
    for call in calls:
        notes: list[str] = []
        if call.name == BUNDLE:
            config = rcc.read_config(tree / str(call.inputs.get("config") or DEFAULT_CONFIG))
            only = set(str(call.inputs.get("only") or "").split())
        elif call.name in r_checks and not shutil.which("Rscript"):
            not_run.append(Call(call.workflow, call.name, call.inputs, "needs Rscript on the PATH"))
            continue
        elif call.name in checks or call.name in r_checks:
            step, filled = ({}, {}) if call.local else clone_step(call.name)
            if filled and not sites.listing and not filled.keys() & event_inputs.keys():
                if not sites.fetch:
                    not_run.append(Call(call.workflow, call.name, call.inputs,
                                        "reads other sites, which --no-fetch leaves out"))
                    continue
                values, reason = clone_sites(call, step, filled, sites)
                if reason:
                    not_run.append(Call(call.workflow, call.name, call.inputs, reason))
                    continue
                read = [m.group(1) for m in map(INPUT_ENV_RE.fullmatch, map(str, step["env"].values())) if m]
                given = {key: value for key, value in call.inputs.items() if key not in read}
                config, notes = caller_config(Call(call.workflow, call.name, {**given, **values}), checks[call.name])
                if has_defaults(step) and not any(values.values()):
                    turned_off = " or its caller turned them off" if any(site_inputs(step, call)) else ""
                    notes.append(f"it reads no other site: '{sites.slug}' has no default sites{turned_off}")
            else:
                config, notes = caller_config(call, {**checks, **r_checks}[call.name])
                if not call.local:
                    notes += [f"CI builds '{name}' in a step that does not run here"
                              for name in computed_inputs(call.name) if name not in event_inputs]
            only = {call.name}
        else:
            not_run.append(call)
            continue
        whole_tree = rcc.as_text(call.inputs.get("whole-tree")) == "true"
        # The bundle never holds an R check, so only its own caller plans one.
        known = {call.name: r_checks[call.name]} if call.name in r_checks else checks
        for check, values in rcc.plan(known, config, base_ref, whole_tree, event_inputs, labels):
            if not only or check.name in only:
                title = check.name if call.name == BUNDLE else f"{check.name} ({call.workflow})"
                jobs.append(Job(title, check, values, notes, call.name == BUNDLE))
    return jobs, not_run


def clean_environment() -> dict[str, str]:
    """The environment without git's per-repository variables.

    A git hook sets ``GIT_DIR``, which would send every command here to the
    hook's repository, whatever directory it runs in.
    """
    local = subprocess.run(["git", "rev-parse", "--local-env-vars"], capture_output=True, text=True, check=True)
    return {name: value for name, value in os.environ.items() if name not in local.stdout.split()}


def git(repo: Path, *args: str, errors: str = "backslashreplace") -> str:
    """Run git in ``repo``, with no hooks, and return its output.

    ``errors`` says how to decode a byte that is not UTF-8. The default can be
    printed, and ``surrogateescape`` gives a path that can be opened.
    """
    done = subprocess.run(["git", "-C", str(repo), "-c", f"core.hooksPath={os.devnull}", *args],
                          capture_output=True, encoding="utf-8", errors=errors, check=False,
                          env={**clean_environment(), **IDENTITY})
    if done.returncode:
        raise rcc.ConfigError(f"git {' '.join(args)}: {(done.stderr or done.stdout).strip()}")
    return done.stdout.strip()


def link_submodules(source: Path, target: Path) -> None:
    """Show ``source``'s checked-out submodules in the worktree ``target``."""
    # -z: without it, git puts quotation marks around some names (#2921).
    for entry in git(target, "ls-files", "--stage", "-z", errors="surrogateescape").split("\0"):
        meta, _, path = entry.partition("\t")
        if not meta.startswith("160000"):
            continue
        folder = target / path
        shown = os.fsencode(path).decode("utf-8", "backslashreplace")
        folder.mkdir(parents=True, exist_ok=True)
        if not (source / path / ".git").exists():
            print(f"Submodule {shown} is not checked out, so a check that reads it skips.")
            continue
        if git(source / path, "rev-parse", "HEAD") != meta.split()[1]:
            print(f"Submodule {shown} is not at the commit the merge pins; update it to match CI.")
        for child in (source / path).iterdir():
            if child.name != ".git":
                (folder / child.name).symlink_to(child)


@contextlib.contextmanager
def merged_tree(repo: Path, base_ref: str):
    """A temporary worktree that holds the merge of ``base_ref`` and the checkout."""
    new = git(repo, "ls-files", "--others", "--exclude-standard").splitlines()
    if new:
        print(f"{len(new)} untracked file(s) left out, such as {new[0]}; stage a file to include it.")
    # ``stash create`` writes a commit of the uncommitted changes and touches
    # neither the checkout nor the stash list; it prints nothing when clean.
    tip = git(repo, "stash", "create") or git(repo, "rev-parse", "HEAD")
    with tempfile.TemporaryDirectory() as parent:
        tree = Path(parent) / "tree"
        try:
            git(repo, "worktree", "add", "--detach", "--quiet", str(tree), tip)
            try:
                git(tree, "merge", "--quiet", "--no-edit", "--no-ff", "--no-gpg-sign", base_ref)
            except rcc.ConfigError as err:
                conflicts = git(tree, "diff", "--name-only", "--diff-filter=U").splitlines()
                if not conflicts:
                    raise
                raise rcc.ConfigError(f"the branch conflicts with {base_ref} in: {', '.join(conflicts)}. "
                                      "Merge it first, or pass --no-merge") from err
            link_submodules(repo, tree)
            yield tree
        finally:
            with contextlib.suppress(rcc.ConfigError):  # nothing to remove when "add" failed
                git(repo, "worktree", "remove", "--force", str(tree))
    git(repo, "worktree", "prune")


def run_job(job: Job, tree: Path) -> tuple[Job, int, str]:
    """Run one check in ``tree`` and return its exit status and output."""
    env = [f"{name}={value}" for name, value in job.check.environment(job.values).items()]
    env += [rcc.BUNDLE_ENV] if job.bundled else []
    script = str(job.check.script)
    command = ["Rscript", script] if script.endswith(".R") else [sys.executable, "-u", script]
    done = subprocess.run(
        ["bash", str(rcc.RUN_CHECK), job.check.name, *env, "--", *command],
        cwd=tree, capture_output=True, text=True, check=False,
        env={**clean_environment(), "RUN_CHECK_SUMMARY": os.devnull})
    return job, done.returncode, done.stdout + done.stderr


def print_not_run(not_run: list[Call]) -> None:
    """List the calls this script cannot run."""
    if not_run:
        print(f"{len(not_run)} call(s) cannot run here, so read them in CI:")
        for call in not_run:
            print(f"  {call.name} ({call.workflow})" + (f": {call.reason}" if call.reason else ""))


def report(results: list[tuple[Job, int, str]]) -> int:
    """Print each finding and the counts, and return the exit status."""
    failed = []
    skipped = []
    for job, status, output in results:
        findings = [line for line in output.splitlines() if line.startswith(("::error", "::warning"))]
        if SKIP_RE.search(output):
            skipped.append(job.title)
        if status:
            failed.append(job.title)
        if status or findings:
            print(f"\n{'FAILED' if status else 'warned'}: {job.title}")
            print("\n".join(findings) if findings else output.rstrip())
    for job, _, _ in results:
        for note in job.notes:
            print(f"\n{job.title}: {note}, so its result can differ from CI's.")
    print(f"\n{len(results) - len(skipped)} check(s) ran, {len(failed)} failed"
          + (f": {', '.join(failed)}" if failed else "."))
    if skipped:
        print(f"{len(skipped)} check(s) skipped, so read them in CI: {', '.join(skipped)}")
    return 1 if failed else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repo", type=Path, default=Path("."), help="the consumer repository's checkout")
    parser.add_argument("--base-ref", default="origin/main", help="the ref the pull request merges into")
    parser.add_argument("--no-merge", action="store_true", help="run in the checkout, without merging the base")
    parser.add_argument("--no-fetch", action="store_true", help="use the base ref as it is, without fetching it")
    parser.add_argument("--input", action="append", default=[], metavar="NAME=VALUE",
                        help="an event value, such as pr-body, for every check that declares it")
    parser.add_argument("--input-file", action="append", default=[], metavar="NAME=PATH",
                        help="as --input, reading the value from a file")
    parser.add_argument("--list", action="store_true", help="print what would run, and stop")
    args = parser.parse_args(argv)
    try:
        event_inputs = rcc.parse_inputs(args.input, args.input_file)
        labels = rcc.parse_labels(event_inputs.pop("pr-labels", ""))
        repo = Path(git(args.repo, "rev-parse", "--show-toplevel"))
        remote, slash, branch = args.base_ref.partition("/")
        if slash and not (args.no_fetch or args.list) and remote in git(repo, "remote").split():
            git(repo, "fetch", "--quiet", remote, branch)
        git(repo, "rev-parse", "--verify", "--quiet", f"{args.base_ref}^{{commit}}")
        checkout = contextlib.nullcontext(repo) if args.no_merge else merged_tree(repo, args.base_ref)
        with tempfile.TemporaryDirectory() as folder, checkout as tree:
            calls = find_calls(tree)
            if not calls:
                raise rcc.ConfigError(f"no pull_request workflow in {repo} calls a gha workflow")
            jobs, not_run = plan_jobs(calls, rcc.discover(), tree, args.base_ref, event_inputs, labels,
                                      Sites(repository_slug(repo), Path(folder), not args.no_fetch, args.list))
            if args.list:
                print("\n".join(job.title for job in jobs))
                print_not_run(not_run)
                return 0
            with ThreadPoolExecutor(max_workers=4) as pool:
                results = list(pool.map(lambda job: run_job(job, tree), jobs))
    except (rcc.ConfigError, yaml.YAMLError, OSError) as err:
        print(f"::error title=run-caller-checks::{err}")
        return 2
    status = report(results)
    print_not_run(not_run)
    return status


if __name__ == "__main__":
    sys.exit(main())
