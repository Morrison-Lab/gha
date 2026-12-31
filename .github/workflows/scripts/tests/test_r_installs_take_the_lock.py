"""Every step that installs R packages where other jobs may share the library takes the lock (gha#1424).

The jobs of a self-hosted runner's user share one R library. Two installs of a
package there at once fail, so each one runs through with-r-install-lock.sh, or
into a library of the job's own, which r-lib/actions/setup-r sets up.
"""

import re
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

WORKFLOWS = Path(__file__).resolve().parents[2]
if (WORKFLOWS / ".restored-from-default-branch").exists():
    pytest.skip("workflows restored from the default branch", allow_module_level=True)
ROOT = WORKFLOWS.parents[1]

# A call, not a mention: `remotes::install_deps` in a log message has no "(".
INSTALLS = re.compile(
    r"R CMD INSTALL|pak::(pak|\w*install\w*)\(|(remotes|devtools)::install\w*\(|install\.packages\("
    r"|renv::(restore|install|update)\("
    r"|install-lint-packages\.R|install-spelling\.R|hold-knitr\.R|install-with-pak\.R")
LOCK = "with-r-install-lock.sh"
HEREDOC = re.compile(r"<<-?\s*(['\"]?)(\w+)\1")
# preview/action.yml also skips setup-r on a runner with Quarto and no sudo. Such a runner is
# self-hosted, where preview.yml turns on preinstalled-toolchain, which skips setup-r-dependencies
# (test_self_hosted_toolchain.py).
NOT_ON_A_SHARED_LIBRARY = {"", "steps.quarto-skip.outputs.skip != 'true'"}


def step_lists():
    """Each composite action's or workflow job's steps, but for the selftests on hosted runners."""
    files = [*ROOT.glob("*/action.yml"), *ROOT.glob(".github/actions/*/action.yml"),
             *(p for p in WORKFLOWS.glob("*.yml") if not p.name.startswith("_selftest"))]
    for path in sorted(files):
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        name = str(path.relative_to(ROOT))
        if "runs" in data:
            yield name, data["runs"].get("steps", [])
        for job, body in (data.get("jobs") or {}).items():
            yield f"{name} {job}", body.get("steps", [])


LISTS = list(step_lists())
RUNS = [(f"{name}: {step.get('name')}", step["run"]) for name, steps in LISTS
        for step in steps if INSTALLS.search(step.get("run", ""))]
USES = [(name, steps) for name, steps in LISTS
        if any("/setup-r-dependencies@" in step.get("uses", "") for step in steps)]


def commands(run):
    """The script's lines without comments, each heredoc joined to the line that opens it."""
    lines = iter(run.splitlines())
    for line in lines:
        if line.lstrip().startswith("#"):
            continue
        heredoc = HEREDOC.search(line)
        if heredoc:
            body = iter(lambda: next(lines).strip(), heredoc[2])
            line = "\n".join([line, *body])
        yield line


def unlocked(run):
    """The install commands that do not take the lock, by name or through an array that holds it."""
    arrays = re.findall(rf"(\w+)=\([^\n]*{re.escape(LOCK)}", run)
    through = [LOCK, *(f"{name}=(" for name in arrays), *(f'"${{{name}[@]}}"' for name in arrays)]
    return [line for line in commands(run)
            if INSTALLS.search(line) and not any(text in line for text in through)]


def condition(step):
    text = str(step.get("if") or "")
    return " ".join(text.replace("${{", "").replace("}}", "").split())


def terms(step):
    return set(condition(step).split(" && "))


def test_the_known_installs_are_covered():
    names = {name for name, _ in RUNS}
    assert names >= {
        "lint-changed-files/action.yml: Install package", "lint-changed-lines/action.yml: Install package",
        "preview/action.yml: Install local package", "quarto-publish/action.yml: Install local package",
        ".github/workflows/update-snapshots.yml update-snapshots: Install R dependencies (preinstalled R)"}
    assert "lint-changed-lines/action.yml" in {name for name, _ in USES}


@pytest.mark.parametrize("run", [run for _, run in RUNS], ids=[name for name, _ in RUNS])
def test_an_install_step_takes_the_lock(run):
    assert unlocked(run) == []


@pytest.mark.parametrize("run, count", [
    (f"# {LOCK}\nR CMD INSTALL .", 1),
    (f"bash {LOCK} R CMD INSTALL a\nR CMD INSTALL b", 1),
    (f"bash {LOCK} Rscript - <<'EOF_R'\nremotes::install_github('a')\nEOF_R\nR CMD INSTALL b", 1),
    ("Rscript -e 'renv::restore()'\nRscript -e 'pak::pak()'\nRscript -e 'devtools::install()'", 3),
    (f"with=(bash {LOCK} Rscript)\n\"${{with[@]}}\" -e 'pak::pak()'\nRscript -e 'pak::pak()'", 1),
])
def test_an_unlocked_install_is_found(run, count):
    assert len(unlocked(run)) == count


@pytest.mark.parametrize("steps", [steps for _, steps in USES], ids=[name for name, _ in USES])
def test_setup_r_dependencies_has_a_library_of_its_own(steps):
    """setup-r sets one up under the same condition, or a step runs use-job-r-library.sh."""
    at = next(i for i, step in enumerate(steps) if "/setup-r-dependencies@" in step.get("uses", ""))
    before = steps[:at]
    met = terms(steps[at]) | NOT_ON_A_SHARED_LIBRARY
    assert any("scripts/use-job-r-library.sh" in step.get("run", "") for step in before) or any(
        terms(step) <= met for step in before if "/setup-r@" in step.get("uses", ""))


RENV = [(name, steps) for name, steps in LISTS
        if any("/setup-renv@" in step.get("uses", "") for step in steps)]


@pytest.mark.parametrize("steps", [steps for _, steps in RENV], ids=[name for name, _ in RENV])
def test_renv_is_installed_under_the_lock_before_setup_renv(steps):
    """setup-renv runs install.packages("renv") without the lock, so a step installs it first (gha#3110).

    On a runner that skips setup-r the user library is shared. The step runs
    whenever setup-renv does, unless setup-r ran under the same condition.
    """
    at = next(i for i, step in enumerate(steps) if "/setup-renv@" in step.get("uses", ""))
    before = steps[:at]
    met = terms(steps[at]) | NOT_ON_A_SHARED_LIBRARY
    locked = [step for step in before if LOCK in step.get("run", "")
              and 'install.packages("renv")' in step.get("run", "")]
    assert any(terms(step) <= met for step in locked) or any(
        terms(step) <= met for step in before if "/setup-r@" in step.get("uses", ""))


def test_the_job_library_holds_pak():
    """setup-r-dependencies installs pak into R_LIB_FOR_PAK, the site library unless set (gha#3110)."""
    script = (ROOT / "scripts/use-job-r-library.sh").read_text(encoding="utf-8")
    assert '"R_LIB_FOR_PAK=$library"' in script


def test_the_lint_job_leaves_the_shared_library_alone_when_the_runner_has_r():
    """The step that sets the library runs whenever setup-r-dependencies does and setup-r does not."""
    steps = dict(LISTS)["lint-changed-lines/action.yml"]
    by_name = {step["name"]: step for step in steps}
    library = condition(by_name["Use a library of this job's own (installed R)"])
    dependencies = condition(by_name["Set up R dependencies (DESCRIPTION)"])
    assert library == f"steps.r.outputs.present == 'true' && {dependencies}"
    assert condition(by_name["Set up R"]) == "steps.r.outputs.present != 'true'"
