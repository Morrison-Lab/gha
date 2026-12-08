"""The "Render Quarto project" step runs quarto-publish/render-site.sh.

The step moved out of action.yml so a cluster job can run it (gha#1563). These
cases run the script against a stub `quarto` and pin what the inline step did:
the per-format split render, the warning gate, and the forbidden-pattern gate.
"""

import os
import pathlib
import stat
import subprocess

import pytest
import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "quarto-publish" / "render-site.sh"

STUB_QUARTO = """#!/usr/bin/env bash
printf '%s\\n' "$*" >> "$QUARTO_CALLS"
mkdir -p site/site_libs
if [ -n "${STUB_OUTPUT:-}" ]; then printf '%s\\n' "$STUB_OUTPUT"; fi
"""


def render(tmp_path, **env):
    """Run the script in tmp_path and return (result, quarto call lines)."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(parents=True)
    quarto = bin_dir / "quarto"
    quarto.write_text(STUB_QUARTO, encoding="utf-8")
    quarto.chmod(quarto.stat().st_mode | stat.S_IXUSR)
    calls = tmp_path / "calls.txt"
    full_env = {
        **os.environ,
        "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
        "QUARTO_CALLS": str(calls),
        "PROJECT_PATH": ".",
        "OUTPUT_DIR": "site",
        "RENDER_PROFILE": "website",
        "FORMATS": "html pdf",
        "PER_FILE_FORMATS": "",
        "PER_FILE_SCRIPT": str(ROOT / "quarto-publish" / "render-per-file.py"),
        "REDIRECT_STUBS_SCRIPT": str(ROOT / "quarto-publish" / "redirect-stubs.py"),
        "FAIL_ON_WARN": "false",
        "FORBID_PATTERNS": "",
        "SETUP_JULIA": "false",
        **env,
    }
    result = subprocess.run(["bash", str(SCRIPT)], cwd=tmp_path, env=full_env,
                            capture_output=True, text=True)
    lines = calls.read_text(encoding="utf-8").splitlines() if calls.exists() else []
    return result, lines


def test_each_format_renders_once_and_later_ones_keep_the_output(tmp_path):
    result, calls = render(tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr
    assert [c.split("--to ")[1].split()[0] for c in calls] == ["html", "pdf"]
    assert "--no-clean" not in calls[0]
    assert "--no-clean" in calls[1]
    assert all("--profile website" in c for c in calls)


def test_no_formats_is_one_render_of_the_project(tmp_path):
    result, calls = render(tmp_path, FORMATS="")
    assert result.returncode == 0, result.stdout + result.stderr
    assert len(calls) == 1 and "--to" not in calls[0]


def test_a_warning_fails_only_when_asked(tmp_path):
    ok, _ = render(tmp_path / "off", STUB_OUTPUT="WARN something")
    assert ok.returncode == 0
    bad, _ = render(tmp_path / "on", FAIL_ON_WARN="true", STUB_OUTPUT="WARN something")
    assert bad.returncode == 1


def test_r_and_pandoc_warnings_fail_unless_allowed(tmp_path):
    log = "Warning message:\nThe downlit and xml2 packages are required for code linking"
    bad, _ = render(tmp_path / "r", FAIL_ON_WARN="true", STUB_OUTPUT=log)
    assert bad.returncode == 1
    assert "::error title=Quarto render warning" in bad.stdout
    ok, _ = render(tmp_path / "allowed", FAIL_ON_WARN="true", STUB_OUTPUT=log,
                   ALLOW_PATTERNS="downlit and xml2")
    assert ok.returncode == 0, ok.stdout + ok.stderr
    pandoc, _ = render(tmp_path / "pandoc", FAIL_ON_WARN="true",
                       STUB_OUTPUT="[WARNING] Could not convert TeX math x")
    assert pandoc.returncode == 1


def test_a_forbidden_pattern_fails_the_render(tmp_path):
    result, _ = render(tmp_path, FORBID_PATTERNS="  nope  \n", STUB_OUTPUT="a nope line")
    assert result.returncode == 1
    assert "forbidden pattern 'nope'" in result.stdout + result.stderr


def test_skip_project_render_runs_only_the_per_file_pass(tmp_path):
    tmp_path.mkdir(parents=True, exist_ok=True)
    stub = tmp_path / "per-file.py"
    marker = tmp_path / "per-file-ran.txt"
    stub.write_text(f"import sys\nopen({str(marker)!r}, 'w').write(' '.join(sys.argv[1:]))\n",
                    encoding="utf-8")
    result, calls = render(tmp_path, SKIP_PROJECT_RENDER="true", PER_FILE_FORMATS="pdf",
                           PER_FILE_SCRIPT=str(stub))
    # No whole-project render ran, and the per-file pass did (gha#1420).
    assert result.returncode == 0, result.stdout + result.stderr
    assert calls == []
    assert marker.read_text(encoding="utf-8") == ". site pdf"
    assert "Skipping the whole-project render" in result.stdout


def per_file_stub(tmp_path):
    """Write a per-file script that records its arguments; return (stub, marker)."""
    tmp_path.mkdir(parents=True, exist_ok=True)
    stub = tmp_path / "per-file.py"
    marker = tmp_path / "per-file-ran.txt"
    stub.write_text(f"import sys\nopen({str(marker)!r}, 'w').write(' '.join(sys.argv[1:]))\n",
                    encoding="utf-8")
    return stub, marker


def test_a_format_in_both_lists_renders_only_one_file_at_a_time(tmp_path):
    stub, marker = per_file_stub(tmp_path)
    result, calls = render(tmp_path, FORMATS="html pdf", PER_FILE_FORMATS="html",
                           PER_FILE_SCRIPT=str(stub))
    # html leaves the whole-project pass, so pdf is its first render (mds#964).
    assert result.returncode == 0, result.stdout + result.stderr
    assert [c.split("--to ")[1].split()[0] for c in calls] == ["pdf"]
    assert "--no-clean" not in calls[0]
    assert marker.read_text(encoding="utf-8") == ". site html"


def test_every_format_in_both_lists_runs_no_whole_project_render(tmp_path):
    stub, marker = per_file_stub(tmp_path)
    result, calls = render(tmp_path, FORMATS="html", PER_FILE_FORMATS="html\npdf",
                           PER_FILE_SCRIPT=str(stub))
    # Not the no-formats single render of the whole project.
    assert result.returncode == 0, result.stdout + result.stderr
    assert calls == []
    assert marker.read_text(encoding="utf-8") == ". site html pdf"


def test_skip_project_render_without_per_file_formats_fails(tmp_path):
    result, calls = render(tmp_path, SKIP_PROJECT_RENDER="true")
    assert result.returncode == 1
    assert calls == []
    assert "per-file-formats is empty" in result.stdout + result.stderr


PROFILE_QUARTO = """#!/usr/bin/env bash
if [ "$1" = inspect ]; then
  echo '{"config": {"project": {"render": ["*.qmd"]}}, "files": {"input": []}}'
  exit 0
fi
printf '%s\\n' "$*" >> "$QUARTO_CALLS"
mkdir -p site/site_libs
"""


def test_the_stub_skip_render_keeps_the_default_profile(tmp_path):
    # mds sets `profile: default: website` and keeps its render list there.
    # An explicit --profile drops the default, so a bare `gha-skip-stubs`
    # rendered no page in docx and revealjs, and exited 0.
    pytest.importorskip("yaml")
    tmp_path.mkdir(parents=True, exist_ok=True)
    (tmp_path / "_quarto.yml").write_text("profile:\n  default: website\n", encoding="utf-8")
    (tmp_path / "_quarto-website.yml").write_text('project:\n  render:\n    - "*.qmd"\n',
                                                  encoding="utf-8")
    (tmp_path / "s.qmd").write_text("---\nredirect-stub: true\n---\n", encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if k != "QUARTO_PROFILE"}
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    quarto = bin_dir / "quarto"
    quarto.write_text(PROFILE_QUARTO, encoding="utf-8")
    quarto.chmod(quarto.stat().st_mode | stat.S_IXUSR)
    calls = tmp_path / "calls.txt"
    env.update({
        "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
        "QUARTO_CALLS": str(calls), "PROJECT_PATH": ".", "OUTPUT_DIR": "site",
        "RENDER_PROFILE": "", "FORMATS": "html docx", "PER_FILE_FORMATS": "",
        "PER_FILE_SCRIPT": str(ROOT / "quarto-publish" / "render-per-file.py"),
        "REDIRECT_STUBS_SCRIPT": str(ROOT / "quarto-publish" / "redirect-stubs.py"),
        "FAIL_ON_WARN": "false", "FORBID_PATTERNS": "", "SETUP_JULIA": "false",
    })
    result = subprocess.run(["bash", str(SCRIPT)], cwd=tmp_path, env=env,
                            capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr
    lines = calls.read_text(encoding="utf-8").splitlines()
    assert "--profile" not in lines[0]
    assert "--profile website,gha-skip-stubs" in lines[1]


INSPECT_QUARTO = """#!/usr/bin/env bash
if [ "$1" = inspect ]; then
  if [ "$2" = . ]; then
    python3 -c 'import json, os, sys; print(json.dumps({"files": {"input": sys.argv[1:]}}))' "$PWD"/page*.qmd
  else
    echo '{"formats": {"html": {}, "pdf": {}}}'
  fi
  exit 0
fi
printf '%s\\n' "$*" >> "$QUARTO_CALLS"
"""


def per_file(tmp_path, shard, pages=5):
    """Run render-per-file.py over `pages` pages as shard `shard`; return (result, rendered)."""
    project = tmp_path / "project"
    project.mkdir(parents=True)
    for i in range(pages):
        (project / f"page{i}.qmd").write_text("---\ntitle: x\n---\n", encoding="utf-8")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    quarto = bin_dir / "quarto"
    quarto.write_text(INSPECT_QUARTO, encoding="utf-8")
    quarto.chmod(quarto.stat().st_mode | stat.S_IXUSR)
    calls = tmp_path / "calls.txt"
    env = {**os.environ, "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
           "QUARTO_CALLS": str(calls), "PER_FILE_SHARD": shard}
    result = subprocess.run(
        ["python3", str(ROOT / "quarto-publish" / "render-per-file.py"), str(project), "site", "pdf"],
        cwd=project, env=env, capture_output=True, text=True)
    lines = calls.read_text(encoding="utf-8").splitlines() if calls.exists() else []
    return result, [line.split()[1] for line in lines]


def test_shards_render_each_file_exactly_once(tmp_path):
    seen = []
    for i in (1, 2, 3):
        result, rendered = per_file(tmp_path / str(i), f"{i}/3")
        assert result.returncode == 0, result.stdout + result.stderr
        seen += rendered
    assert sorted(seen) == [f"page{i}.qmd" for i in range(5)]


def test_no_shard_renders_every_file(tmp_path):
    result, rendered = per_file(tmp_path, "")
    assert result.returncode == 0, result.stdout + result.stderr
    assert len(rendered) == 5


def test_a_shard_dealt_no_file_succeeds(tmp_path):
    result, rendered = per_file(tmp_path, "4/4", pages=2)
    assert result.returncode == 0, result.stdout + result.stderr
    assert rendered == []
    # The composite's "Verify rendered output exists" step needs the directory.
    assert (tmp_path / "project" / "site").is_dir()


def test_a_malformed_shard_fails(tmp_path):
    for bad in ("0/2", "3/2", "1", "a/b"):
        result, rendered = per_file(tmp_path / bad.replace("/", "_"), bad)
        assert result.returncode == 1, bad
        assert rendered == []


def test_the_action_runs_the_script_with_the_same_environment():
    action = yaml.safe_load((ROOT / "quarto-publish" / "action.yml").read_text(encoding="utf-8"))
    step = next(s for s in action["runs"]["steps"] if s.get("name") == "Render Quarto project")
    # The render holds a per-host render slot (gha#2062).
    assert step["run"] == 'bash "$SLOT_SCRIPT" bash "$GITHUB_ACTION_PATH/render-site.sh"'
    assert step["env"]["SLOT_SCRIPT"].endswith('/../scripts/with-render-slot.sh')
    for name in ("PROJECT_PATH", "OUTPUT_DIR", "RENDER_PROFILE", "FORMATS",
                 "PER_FILE_FORMATS", "PER_FILE_SHARD", "SKIP_PROJECT_RENDER",
                 "PER_FILE_SCRIPT", "REDIRECT_STUBS_SCRIPT",
                 "FAIL_ON_WARN", "ALLOW_PATTERNS", "FORBID_PATTERNS", "SETUP_JULIA"):
        assert name in step["env"]
