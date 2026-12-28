r"""Unit tests for check-link-citations.

Covers the parentheses that stand in for a citation, the ones that do not,
the hosts that pass, the skips, the repository with no bibliography, main()'s
exit codes under the CLC_ prefix, and the defaults the action, the reusable
workflow and the script must agree on. The diff model is the shared engine in
check-write-idiom, which has its own tests.

The script's name has a hyphen, so load it by path.
"""

import importlib.util
import re
import subprocess
from pathlib import Path

import pytest

_DIR = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "check_link_citations", _DIR / "check-link-citations.py"
)
assert _spec is not None and _spec.loader is not None
clc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(clc)

HOSTS = clc.DEFAULT_SKIP_HOSTS.split()
UBUNTU = "[Ubuntu's tutorial on checking a download](https://ubuntu.com/tutorials/how-to-verify-ubuntu)"


def urls(links: str) -> str:
    """The URLs of the links in a piece of Markdown, as a finding holds them."""
    return " and ".join(clc.URL_RE.findall(links))


def found(text: str, hosts=None):
    """{line: URLs} for a document given as one string."""
    hits, _ = clc.scan_file(text.split("\n"), HOSTS if hosts is None else hosts)
    return {h.line: h.links for h in hits}


# -- findings ----------------------------------------------------------------

@pytest.mark.parametrize("text, links", [
    (f"The checksum confirms the download ({UBUNTU}).", UBUNTU),  # mcs#274
    (f"({UBUNTU}).", UBUNTU),
    (f"It helps (see {UBUNTU}).", UBUNTU),
    (f"It helps (see also {UBUNTU})! More.", UBUNTU),
    ("It holds ([a](https://x.org/a), [b](https://x.org/b)).", "[a](https://x.org/a), [b](https://x.org/b)"),
    ("It holds ([a](https://x.org/a) and [b](https://x.org/b)).", "[a](https://x.org/a) and [b](https://x.org/b)"),
    ("A cat ([Wikipedia](https://en.wikipedia.org/wiki/Cat_(animal))).",
     "[Wikipedia](https://en.wikipedia.org/wiki/Cat_(animal))"),
    ("*It holds ([a](https://x.org/a)).*", "[a](https://x.org/a)"),
    ("One host passes ([a](https://github.com/o/r), [b](https://x.org/b)).",
     "[a](https://github.com/o/r), [b](https://x.org/b)"),
    ("Not GitHub ([a](https://notgithub.com/o)).", "[a](https://notgithub.com/o)"),
])
def test_flagged(text, links):
    assert found(text) == {1: urls(links)}


# -- not flagged -------------------------------------------------------------

@pytest.mark.parametrize("text", [
    "See [the guide](https://x.org/a).",
    "It holds ([a](https://x.org/a)) in every case.",
    "It holds ([a](https://x.org/a)), and more.",
    "It holds (version 3, [a](https://x.org/a)).",
    "It holds ([a](https://x.org/a)) [@key].",
    "It holds ([a](other-page.qmd)).",
    "It holds ([a](#def-x)).",
    "It is fixed ([gha#1](https://github.com/Morrison-Lab/gha/issues/1)).",
    "It is defined ([mds](https://morrison-lab.github.io/mds/)).",
    "It holds ([a](https://pages.github.com/a)).",
    "Version ([a](https://x.org/a)).5 is odd.",
])
def test_unflagged_forms(text):
    assert found(text) == {}


def test_skip_hosts_can_be_changed():
    text = "It holds ([a](https://x.org/a)). It is fixed ([b](https://github.com/o/r))."
    assert found(text, hosts=["x.org"]) == {1: "https://github.com/o/r"}


@pytest.mark.parametrize("text", [
    f"```\nIt helps ({UBUNTU}).\n```",
    f"Type `It helps ({UBUNTU}).` here.",
    f"<!-- It helps ({UBUNTU}). -->",
    f"---\nabstract: 'It helps ({UBUNTU}).'\n---\nbody",
])
def test_code_comments_and_front_matter_are_skipped(text):
    assert found(text) == {}


def test_allow_comment_needs_a_reason():
    allow = "<!-- check-link-citations: allow: names the download page -->"
    assert found(f"It helps ({UBUNTU}). {allow}") == {}
    assert found(f"{allow}\nIt helps ({UBUNTU}).") == {}
    for bare in ("allow", "allow:"):
        assert found(f"It helps ({UBUNTU}). <!-- check-link-citations: {bare} -->") == {1: urls(UBUNTU)}


def test_long_line_is_read_quickly():
    # A line of near-matches must not backtrack for long.
    assert found("([a](https://x.org/a), " * 3000) == {}


def test_message_names_the_fix_and_the_source():
    message = clc.format_message(clc.Finding(2, urls(UBUNTU)))
    assert urls(UBUNTU) in message and "[@key]" in message and "ai-config#6605" in message


# -- main(): the shared engine under this check's prefix and wording ---------

def _repo(tmp_path, bibliography=True):
    """A git repo with one commit; returns its path and a git runner."""
    def git(*args):
        subprocess.run(["git", *args], cwd=tmp_path, check=True,
                       capture_output=True)
    git("init", "-q", "-b", "main")
    git("config", "user.email", "t@example.com")  # phi-allow
    git("config", "user.name", "t")
    (tmp_path / "_quarto.yml").write_text(
        "project:\n  type: website\n" + ("bibliography: references.bib\n" if bibliography else ""))
    git("add", "-A")
    git("commit", "-q", "-m", "base")
    return tmp_path, git


def _main_env(monkeypatch, repo, **extra):
    monkeypatch.chdir(repo)
    for key in ("GLOBS", "PATHS_IGNORE", "FAIL", "WHOLE_TREE", "SKIP_HOSTS"):
        monkeypatch.delenv(f"CLC_{key}", raising=False)
    monkeypatch.setenv("CLC_BASE_REF", "HEAD")
    for key, value in extra.items():
        monkeypatch.setenv(key, value)


def test_main_fails_by_default_and_warns_when_fail_is_off(tmp_path, monkeypatch, capsys):
    repo, git = _repo(tmp_path)
    (repo / "page.qmd").write_text(f"prose\nIt helps ({UBUNTU}).\n")
    git("add", "-A")
    _main_env(monkeypatch, repo)
    assert clc.main() == 1
    assert "::error file=page.qmd,line=2::" in capsys.readouterr().out
    monkeypatch.setenv("CLC_FAIL", "false")
    assert clc.main() == 0
    assert "::warning file=page.qmd,line=2::" in capsys.readouterr().out


def test_main_passes_a_repository_with_no_bibliography(tmp_path, monkeypatch, capsys):
    repo, git = _repo(tmp_path, bibliography=False)
    (repo / "page.qmd").write_text(f"It helps ({UBUNTU}).\n")
    git("add", "-A")
    _main_env(monkeypatch, repo)
    assert clc.main() == 0
    assert "nowhere to add an entry" in capsys.readouterr().out


def test_main_reads_a_bibliography_set_on_a_page(tmp_path, monkeypatch, capsys):
    repo, git = _repo(tmp_path, bibliography=False)
    (repo / "page.qmd").write_text(f"---\nbibliography: refs.bib\n---\n\nIt helps ({UBUNTU}).\n")
    git("add", "-A")
    _main_env(monkeypatch, repo)
    assert clc.main() == 1


def test_main_outside_a_repository_is_an_error(tmp_path, monkeypatch):
    _main_env(monkeypatch, tmp_path)
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path.parent))
    with pytest.raises(RuntimeError, match="git grep failed"):
        clc.main()


def test_main_reports_only_added_lines_and_no_markdown(tmp_path, monkeypatch, capsys):
    repo, git = _repo(tmp_path)
    (repo / "page.qmd").write_text(f"It helps ({UBUNTU}).\n")
    git("add", "-A")
    git("commit", "-q", "-m", "old prose")
    (repo / "page.qmd").write_text(f"It helps ({UBUNTU}).\nNew prose.\n")
    (repo / "NOTES.md").write_text(f"It helps ({UBUNTU}).\n")
    git("add", "-A")
    _main_env(monkeypatch, repo)
    assert clc.main() == 0
    assert "No sentence uses a link" in capsys.readouterr().out


def test_main_without_base_skips_under_its_own_name(tmp_path, monkeypatch, capsys):
    repo, git = _repo(tmp_path)
    (repo / "page.qmd").write_text(f"It helps ({UBUNTU}).\n")
    git("add", "-A")
    _main_env(monkeypatch, repo, CLC_BASE_REF="")
    assert clc.main() == 0
    assert capsys.readouterr().out.startswith("Skipping the link-citations check")


# -- the action, the workflow and the script agree ---------------------------

def test_defaults_agree_across_action_workflow_and_script():
    workflows = _DIR.parent / ".github/workflows"
    if (workflows / ".restored-from-default-branch").is_file():
        # The review job restores the default branch's workflows (gha#765),
        # which may not hold this one yet.
        pytest.skip("workflows restored from the default branch")
    action = (_DIR / "action.yml").read_text()
    workflow = (workflows / "check-link-citations.yml").read_text()
    for text in (action, workflow):
        assert f"default: '{clc.DEFAULT_GLOBS}'" in text
        assert f"default: '{clc.DEFAULT_SKIP_HOSTS}'" in text
    assert clc._DEFAULT_FAIL is True
    assert re.search(r"fail:\n(?:.*\n)*?\s+default: 'true'", action)
    assert re.search(r"fail:\n(?:.*\n)*?\s+default: true", workflow)


def test_action_passes_every_input_to_the_script_under_the_clc_prefix():
    action = (_DIR / "action.yml").read_text()
    for var in ("BASE_REF", "WHOLE_TREE", "GLOBS", "PATHS_IGNORE", "FAIL", "SKIP_HOSTS"):
        assert f"CLC_{var}:" in action
