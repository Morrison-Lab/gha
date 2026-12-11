"""Unit tests for check-submodule-includes.

Covers how an include target resolves (relative to the file, to each
directory above it, and from the root), which submodules are blocked (read
from `.gitmodules`, minus the allowed ones), what does not count (an escaped
shortcode, a path that only shares a prefix with a submodule), the allow
pragma and its reason, diff scoping, the skip-not-fallback guard, and the
defaults the action, the reusable workflow and the script must agree on.

The script's name has a hyphen, so load it by path.
"""

import importlib.util
import subprocess
from pathlib import Path

import pytest

_DIR = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "check_submodule_includes", _DIR / "check-submodule-includes.py"
)
assert _spec is not None and _spec.loader is not None
csi = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(csi)

BLOCKED = ["mcs", "vendor/mds"]
INC = "{{< include %s >}}"


def found(rel: str, text: str, blocked=BLOCKED):
    """(line, submodule) of each finding, for a document string."""
    return [(f.line, f.submodule)
            for f in csi.scan_file(rel, text.split("\n"), blocked)]


# -- resolution ----------------------------------------------------------------

def test_resolutions_walk_up_from_the_file():
    assert csi.resolutions("chapters/x.qmd", "../mcs/a.qmd") == ["mcs/a.qmd"]
    assert csi.resolutions("chapters/sub/x.qmd", "mcs/a.qmd") == [
        "chapters/sub/mcs/a.qmd", "chapters/mcs/a.qmd", "mcs/a.qmd"]


def test_root_relative_target_resolves_from_the_root():
    assert csi.resolutions("chapters/x.qmd", "/mcs/a.qmd") == ["mcs/a.qmd"]


def test_submodule_paths_reads_git_config_output():
    lines = ["submodule.mcs.path mcs", "submodule.m.path vendor/mds/",
             "submodule.mcs.url https://example.org/x"]
    assert csi.submodule_paths(lines) == ["mcs", "vendor/mds"]
    assert csi.submodule_paths(None) == []


# -- what is flagged -----------------------------------------------------------

def test_include_from_a_submodule_is_flagged():
    doc = "Text.\n\n" + INC % "../mcs/_subfiles/a/_x_def.qmd" + "\n"
    assert found("chapters/p.qmd", doc) == [(3, "mcs")]


def test_include_from_a_nested_submodule_path_is_flagged():
    assert found("p.qmd", INC % "vendor/mds/_x.qmd") == [(1, "vendor/mds")]


def test_nested_include_resolved_from_a_parent_directory_is_flagged():
    # A subfile under chapters/_subfiles/ is included by chapters/p.qmd, so
    # its target resolves from chapters/, not from its own directory.
    assert found("chapters/_subfiles/t/_a.qmd", INC % "../mcs/_x.qmd") == [
        (1, "mcs")]


def test_quoted_target_is_flagged():
    assert found("chapters/p.qmd", INC % '"../mcs/_x.qmd"') == [(1, "mcs")]


def test_include_in_a_code_fence_still_counts():
    # Quarto expands shortcodes inside code too.
    doc = "```\n" + INC % "mcs/_x.qmd" + "\n```\n"
    assert found("p.qmd", doc) == [(2, "mcs")]


# -- what does not count ------------------------------------------------------

def test_own_subfile_is_clean():
    assert found("chapters/p.qmd", INC % "_subfiles/t/_a_def.qmd") == []


def test_allowed_submodule_is_not_blocked():
    assert found("chapters/p.qmd", INC % "../latex-macros/macros.qmd") == []


def test_path_sharing_only_a_prefix_is_clean():
    assert found("p.qmd", INC % "mcs-notes/_x.qmd") == []


def test_escaped_shortcode_is_clean():
    assert found("p.qmd", "{{</* include mcs/_x.qmd */>}}") == []


def test_target_escaping_the_repository_is_clean():
    assert found("p.qmd", INC % "../mcs/_x.qmd") == []


def test_allow_pragma_with_reason_exempts():
    doc = ("<!-- check-submodule-includes: allow: shared table -->\n"
           + INC % "mcs/_x.qmd")
    assert found("p.qmd", doc) == []
    same_line = INC % "mcs/_x.qmd" + \
        " <!-- check-submodule-includes: allow: shared table -->"
    assert found("p.qmd", same_line) == []


def test_allow_pragma_without_reason_exempts_nothing():
    doc = "<!-- check-submodule-includes: allow: -->\n" + INC % "mcs/_x.qmd"
    assert found("p.qmd", doc) == [(2, "mcs")]


def test_message_suggests_a_cross_site_link():
    f = csi.Finding(1, "../mcs/_x.qmd", "mcs")
    assert "@mcs:<id>" in csi.format_message(f)


# -- diff scoping --------------------------------------------------------------

GITMODULES = ('[submodule "mcs"]\n\tpath = mcs\n\turl = https://example.org/mcs\n'
              '[submodule "latex-macros"]\n\tpath = latex-macros\n'
              '\turl = https://example.org/m\n')


def _git(repo, *args):
    subprocess.run(["git", "-C", str(repo), *args], check=True,
                   stdout=subprocess.PIPE, stderr=subprocess.PIPE)


@pytest.fixture
def repo(tmp_path, monkeypatch):
    _git(tmp_path, "init", "-q", "-b", "main")
    _git(tmp_path, "config", "user.email", "t@example.com")  # phi-allow: synthetic test address
    _git(tmp_path, "config", "user.name", "t")
    monkeypatch.chdir(tmp_path)
    _commit(tmp_path, ".gitmodules", GITMODULES)
    return tmp_path


def _write(repo, name, text):
    path = repo / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    _git(repo, "add", name)


def _commit(repo, name, text):
    _write(repo, name, text)
    _git(repo, "commit", "-q", "-m", "c")


OLD = "Intro.\n\n" + INC % "../mcs/_x.qmd" + "\n"


def _run(base, allow=("latex-macros",), whole=False):
    return csi.run_check(base, csi.DEFAULT_GLOBS.split(), [], list(allow), whole)


def test_untouched_include_is_grandfathered(repo):
    _commit(repo, "chapters/p.qmd", OLD)
    _write(repo, "chapters/p.qmd", OLD + "\nA new paragraph.\n")
    report = _run("HEAD")
    assert not report.skipped and report.findings == []


def test_added_include_is_flagged(repo):
    _commit(repo, "chapters/p.qmd", "Intro.\n")
    _write(repo, "chapters/p.qmd", OLD)
    assert [(p, f.line) for p, f in _run("HEAD").findings] == [
        ("chapters/p.qmd", 3)]


def test_moved_include_is_not_flagged(repo):
    _commit(repo, "chapters/p.qmd", OLD)
    _write(repo, "chapters/p.qmd", "Intro.\n")
    _write(repo, "chapters/q.qmd", OLD)
    assert _run("HEAD").findings == []


def test_allowed_submodule_include_is_clean(repo):
    _commit(repo, "chapters/p.qmd", "Intro.\n")
    _write(repo, "chapters/p.qmd", INC % "../latex-macros/macros.qmd")
    assert _run("HEAD").findings == []


def test_allow_input_unblocks_a_submodule(repo):
    _commit(repo, "chapters/p.qmd", "Intro.\n")
    _write(repo, "chapters/p.qmd", OLD)
    assert _run("HEAD", allow=("latex-macros", "mcs")).findings == []


def test_no_gitmodules_means_nothing_is_blocked(repo):
    _git(repo, "rm", "-q", ".gitmodules")
    _git(repo, "commit", "-q", "-m", "c")
    _commit(repo, "chapters/p.qmd", "Intro.\n")
    _write(repo, "chapters/p.qmd", OLD)
    report = _run("HEAD")
    assert not report.skipped and report.findings == []


def test_no_base_ref_skips_instead_of_scanning_the_tree(repo):
    _commit(repo, "chapters/p.qmd", OLD)
    assert _run("").skipped


def test_unresolvable_base_ref_skips(repo):
    _commit(repo, "chapters/p.qmd", OLD)
    assert _run("no-such-ref").skipped


def test_whole_tree_flags_every_include(repo):
    _commit(repo, "chapters/p.qmd", OLD)
    _commit(repo, "README.md", INC % "mcs/_y.qmd")
    report = _run("", whole=True)
    assert [(p, f.line) for p, f in report.findings] == [
        ("README.md", 1), ("chapters/p.qmd", 3)]


def test_paths_ignore_is_honoured(repo):
    _commit(repo, "chapters/p.qmd", OLD)
    ignores = csi.diffscope.compile_ignores(["chapters/**"])
    report = csi.run_check("", csi.DEFAULT_GLOBS.split(), ignores,
                           ["latex-macros"], True)
    assert report.findings == []


# -- defaults agree across script, action and workflow ----------------------

def test_defaults_agree_across_script_action_and_workflow():
    action = (_DIR / "action.yml").read_text(encoding="utf-8")
    workflow = (_DIR.parent / ".github" / "workflows"
                / "check-submodule-includes.yml").read_text(encoding="utf-8")
    assert csi._DEFAULT_FAIL is True
    assert "default: 'true'" in action.split("  fail:")[1].split("runs:")[0]
    assert "default: true" in workflow.split("      fail:")[1].split("jobs:")[0]
    for text in (action, workflow):
        assert f"default: '{csi.DEFAULT_GLOBS}'" in text
        assert f"default: '{csi.DEFAULT_ALLOW}'" in text
    for name in ("BASE_REF", "WHOLE_TREE", "GLOBS", "PATHS_IGNORE",
                 "ALLOW_SUBMODULES", "FAIL"):
        assert f"CSI_{name}" in action


def test_main_exit_codes(repo, monkeypatch):
    _commit(repo, "chapters/p.qmd", OLD)
    monkeypatch.setenv("CSI_WHOLE_TREE", "true")
    assert csi.main() == 1
    monkeypatch.setenv("CSI_FAIL", "false")
    assert csi.main() == 0
