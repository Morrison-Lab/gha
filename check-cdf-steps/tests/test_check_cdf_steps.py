"""Tests for check-cdf-steps."""

import importlib.util
import os
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "check-cdf-steps.py"

_spec = importlib.util.spec_from_file_location("cds", SCRIPT)
cds = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cds)


def chunk(*body, engine="r"):
    return ["Text.", "", f"```{{{engine}}}", *body, "```", ""]


def calls(lines, path="page.qmd", keep=None):
    return [(f.line, f.call) for f in cds.scan_file(lines, keep, path)[0]]


# pds's Wasserstein figure, one of the three step plots in the notes sites
# that this check is meant to find (2026-12-27).
PDS = chunk("#| label: fig-wasserstein-distance-cdf", "#| fig-cap: 'Two CDFs'",
            "ggplot2::ggplot(cdf_long) +", "  ggplot2::geom_step(linewidth = 1) +")


def test_flags_the_pds_figure():
    assert calls(PDS) == [(7, "geom_step")]


@pytest.mark.parametrize("engine, call, name", [
    ("r", "ggplot(d, aes(x)) + stat_ecdf()", "stat_ecdf"),
    ("r", "plot(ecdf(x))", "plot(ecdf"),
    ("r", "plot(stats::ecdf(x))", "plot(stats::ecdf"),
    ("python", "ax.ecdf(x);", "ecdf"),
    ("python", "sns.ecdfplot(x);", "ecdfplot"),
])
def test_a_cdf_call_needs_no_other_word(engine, call, name):
    assert calls(chunk(call, engine=engine)) == [(4, name)]


@pytest.mark.parametrize("engine, setup, call", [
    ("r", "d$cdf <- cumsum(d$pmf)", "geom_step()"),
    ("r", "d$F <- pbinom(d$x, 2, 0.5)", "geom_step()"),
    ("r", "d$q <- stats::qpois(d$p, 3)", "geom_step()"),
    ("r", "#| fig-cap: The quantile function of a coin flip.", "geom_step(direction = 'vh')"),
    ("r", "#| fig-cap: Cumulative distribution of the count.", "geom_step()"),
    ("r", "add_lines(y = ~cdf_x)", "add_trace(line = list(shape = 'hv'))"),
    ("python", "inverse_cdf = 1", 'px.line(d, line_shape="hv")'),
    ("python", "cdf = 1", 'line={"shape": "vh"}'),
    ("python", "cdf = 1", 'ax.step(x, y, where="post");'),
    ("python", "cdf = 1", 'ax.plot(x, y, drawstyle="steps-post");'),
])
def test_a_step_call_beside_a_distribution_word(engine, setup, call):
    assert [line for line, _ in calls(chunk(setup, call, engine=engine))] == [5]


@pytest.mark.parametrize("body", [
    # Step plots of other things, as in rme and lds.
    ["surv <- survfit(Surv(time, event) ~ 1)", "geom_step(aes(y = surv))"],
    ["roc$tpr", "ggplot2::geom_step(direction = 'vh')"],
    ["model.step(x)"],
    # A distribution word inside another word.
    ["abcdfg <- 1", "geom_step()"],
    ["# the sample quantile function type", "geom_step()"],
    # No step call.
    ["d$cdf <- cumsum(d$pmf)", "geom_segment()"],
    ["cdf", "geom_step"],
    ["cdf", "marker = list(shape = 'h')"],
    ["ecdf(x)(3)"],
    # Commented out.
    ["d$cdf", "# geom_step()", "  # stat_ecdf()"],
])
def test_passes(body):
    assert calls(chunk(*body)) == []


def test_each_chunk_is_judged_alone():
    assert calls(chunk("d$cdf") + chunk("geom_step()")) == []


def test_prose_and_plain_fences_pass():
    assert calls(["The cdf uses `geom_step()`.", "stat_ecdf()", "```r", "stat_ecdf()", "```"]) == []


def test_a_longer_fence_holding_a_chunk_is_not_code():
    assert calls(["````markdown", *chunk("stat_ecdf()"), "````"]) == []


def test_tilde_and_indented_chunks_are_read():
    assert calls(["~~~{r}", "stat_ecdf()", "~~~"]) == [(2, "stat_ecdf")]
    assert calls(["- item", "  ```{r}", "  stat_ecdf()", "  ```"]) == [(3, "stat_ecdf")]


@pytest.mark.parametrize("path", ["fig.R", "fig.py"])
def test_a_script_is_one_block(path):
    assert calls(["cdf = 1", "", "x.geom_step()"], path) == [(3, "geom_step")]


@pytest.mark.parametrize("lines", [
    chunk("# check-cdf-steps: allow: a continuous CDF on a fine grid", "stat_ecdf()"),
    chunk("stat_ecdf()  # check-cdf-steps: allow: a continuous sample"),
    chunk("// check-cdf-steps: allow: a schedule", "cdf.step(x)", engine="ojs"),
    ["<!-- check-cdf-steps: allow: a schedule -->", "```{r}", "cdf", "", "geom_step()", "```"],
])
def test_allow_comment(lines):
    assert calls(lines) == []


@pytest.mark.parametrize("lines", [
    chunk("# check-cdf-steps: allow:", "stat_ecdf()"),
    ["<!-- check-cdf-steps: allow: -->", "```{r}", "stat_ecdf()", "```"],
    ["<!-- check-cdf-steps: allow: too far -->", "", "```{r}", "stat_ecdf()", "```"],
])
def test_allow_needs_a_reason_beside_the_call(lines):
    assert len(calls(lines)) == 1


def test_only_added_lines_are_reported():
    lines = chunk("stat_ecdf()", "stat_ecdf()")
    assert calls(lines, keep={5}) == [(5, "stat_ecdf")]


def git(repo, *args):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com",  # phi-allow
                    *args], cwd=repo, check=True, capture_output=True)


def run_main(repo, **env):
    clean = {k: v for k, v in os.environ.items() if not k.startswith("CDS_")}
    return subprocess.run([sys.executable, str(SCRIPT)], cwd=repo, env={**clean, **env},
                          capture_output=True, text=True, check=False)


@pytest.fixture
def repo(tmp_path):
    git(tmp_path, "init", "-q", "-b", "main")
    (tmp_path / "page.qmd").write_text("\n".join(chunk("old + stat_ecdf()")))
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-q", "-m", "base")
    git(tmp_path, "checkout", "-q", "-b", "work")
    return tmp_path


def add(repo, text):
    page = repo / "page.qmd"
    page.write_text(page.read_text() + text)
    git(repo, "commit", "-qam", "add")


NEW = "\n".join(chunk("new + stat_ecdf()"))


def test_diff_scope_reports_only_the_new_chunk(repo):
    add(repo, NEW)
    result = run_main(repo, CDS_BASE_REF="main", CDS_FAIL="true")
    assert result.returncode == 1
    assert result.stdout.count("::error file=page.qmd") == 1


def test_moved_line_is_not_new(repo):
    page = repo / "page.qmd"
    page.write_text("Intro.\n" + page.read_text())
    git(repo, "commit", "-qam", "move")
    assert run_main(repo, CDS_BASE_REF="main", CDS_FAIL="true").returncode == 0


def test_warns_by_default(repo):
    add(repo, NEW)
    result = run_main(repo, CDS_BASE_REF="main")
    assert result.returncode == 0
    assert "::warning file=page.qmd" in result.stdout


def test_no_base_skips(repo):
    result = run_main(repo, CDS_FAIL="true")
    assert result.returncode == 0
    assert "Skipping" in result.stdout


def test_whole_tree_and_paths_ignore(repo):
    assert run_main(repo, CDS_WHOLE_TREE="true", CDS_FAIL="true").returncode == 1
    assert run_main(repo, CDS_WHOLE_TREE="true", CDS_FAIL="true", CDS_PATHS_IGNORE="page.qmd").returncode == 0
    assert run_main(repo, CDS_WHOLE_TREE="true", CDS_FAIL="true", CDS_GLOBS="*.R").returncode == 0


def test_defaults_agree():
    """The script, action.yml and the reusable workflow declare one default."""
    root = HERE.parent.parent
    action = (HERE.parent / "action.yml").read_text()
    workflow = (root / ".github" / "workflows" / "check-cdf-steps.yml").read_text()
    for text in (action, workflow):
        assert f"default: '{cds.DEFAULT_GLOBS}'" in text
    assert cds._DEFAULT_FAIL is False
    assert "default: 'false'" in action.split("  fail:", 1)[1]
    assert "default: false" in workflow.split("  fail:", 1)[1]
