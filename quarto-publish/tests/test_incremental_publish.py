"""An incremental publish renders the planned pages and nothing else (gha#1989).

A stub `quarto` records each command. `test_plan_whole_site.py` in
`preview/tests` covers which pages are planned.
"""

import json
import os
import pathlib
import stat
import subprocess

import pytest
import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]

# Each render replaces `site_libs` with its own format's files, as Quarto does.
STUB_QUARTO = r"""#!/usr/bin/env python3
import json, os, pathlib, shutil, sys
args = sys.argv[1:]
declared = json.loads(os.environ["PAGES"])
if args[0] == "inspect":
    if args[1].endswith(".qmd"):
        print(json.dumps({"formats": {f: {} for f in declared[args[1]]}}))
    else:
        print(json.dumps({"files": {"input": [os.path.abspath(p) for p in declared]}}))
    sys.exit(0)
fmt = args[args.index("--to") + 1] if "--to" in args else "declared"
with open("calls.txt", "a") as handle:
    handle.write(f"{os.path.normpath(args[1])} {fmt} {'keep' if '--no-clean' in args else 'clean'}\n")
if args[1].endswith(".qmd"):
    sys.stdin.read()
shutil.rmtree("_site/site_libs", ignore_errors=True)
pathlib.Path("_site/site_libs", fmt).mkdir(parents=True)
pathlib.Path("_site/site_libs", fmt, "x.js").write_text("x")
if os.environ.get("FAIL_ON") == fmt:
    sys.exit(3)
"""

PAGES = {"index.qmd": ["html"], "a.qmd": ["html", "pdf"], "sub/b.qmd": ["html"], "old.qmd": ["html"]}


@pytest.fixture()
def publish(tmp_path):
    """Run the render step over a project whose last output is in place."""
    def run(planned, formats="", per_file="", **env):
        bin_dir = tmp_path / "bin"
        bin_dir.mkdir(exist_ok=True)
        quarto = bin_dir / "quarto"
        quarto.write_text(STUB_QUARTO, encoding="utf-8")
        quarto.chmod(quarto.stat().st_mode | stat.S_IXUSR)
        for name in PAGES:
            page = tmp_path / name
            page.parent.mkdir(exist_ok=True)
            stub = "redirect-stub: true\n" if name == "old.qmd" else ""
            page.write_text(f"---\ntitle: x\n{stub}---\n", encoding="utf-8")
            frozen = tmp_path / "_freeze" / name[:-4]
            frozen.mkdir(parents=True, exist_ok=True)
        (tmp_path / "_quarto.yml").write_text("project:\n  type: website\n", encoding="utf-8")
        libs = tmp_path / "_site/site_libs/earlier"
        libs.mkdir(parents=True, exist_ok=True)
        (libs / "x.js").write_text("x", encoding="utf-8")
        (tmp_path / "_incremental_pages.txt").write_text("".join(f"{p}\n" for p in planned),
                                                         encoding="utf-8")
        result = subprocess.run(
            ["bash", str(ROOT / "quarto-publish/render-site.sh")], cwd=tmp_path,
            capture_output=True, text=True, stdin=subprocess.DEVNULL,
            env={**os.environ, "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
                 "PAGES": json.dumps(PAGES), "PROJECT_PATH": ".", "OUTPUT_DIR": "_site",
                 "FORMATS": formats, "PER_FILE_FORMATS": per_file,
                 "PER_FILE_SCRIPT": str(ROOT / "quarto-publish/render-per-file.py"),
                 "REDIRECT_STUBS_SCRIPT": str(ROOT / "quarto-publish/redirect-stubs.py"),
                 "SETUP_JULIA": "false", "FAIL_ON_WARN": "false",
                 "INCREMENTAL_MODE": "incremental",
                 "INCREMENTAL_PAGES": "./_incremental_pages.txt", **env})
        calls = tmp_path / "calls.txt"
        lines = calls.read_text(encoding="utf-8").splitlines() if calls.exists() else []
        return result, lines
    return run


def test_only_the_planned_pages_render(publish, tmp_path):
    result, calls = publish(["a.qmd", "sub/b.qmd"])
    assert result.returncode == 0, result.stderr
    assert calls == ["a.qmd declared keep", "sub/b.qmd declared keep"]
    # The unchanged pages' libraries stay, and so do their frozen results.
    assert sorted(p.name for p in (tmp_path / "_site/site_libs").iterdir()) == ["declared", "earlier"]
    assert sorted(p.name for p in (tmp_path / "_freeze").iterdir()) == ["index", "old", "sub"]
    assert not (tmp_path / "_freeze/sub/b").exists()


def test_formats_render_in_their_order_and_keep_each_others_files(publish, tmp_path):
    result, calls = publish(["a.qmd"], formats="revealjs html")
    assert result.returncode == 0, result.stderr
    assert calls == ["a.qmd revealjs keep", "a.qmd html keep"]
    assert sorted(p.name for p in (tmp_path / "_site/site_libs").iterdir()) == [
        "earlier", "html", "revealjs"]


def test_per_file_formats_render_only_where_declared(publish):
    result, calls = publish(["a.qmd", "index.qmd"], formats="html pdf", per_file="pdf")
    assert result.returncode == 0, result.stdout
    assert calls == ["a.qmd html keep", "index.qmd html keep", "a.qmd pdf clean"]


def test_only_per_file_formats(publish):
    result, calls = publish(["a.qmd"], formats="pdf", per_file="pdf")
    assert result.returncode == 0, result.stdout
    assert calls == ["a.qmd pdf clean"]


def test_no_planned_page_declares_the_per_file_format(publish):
    result, calls = publish(["index.qmd"], formats="html", per_file="pdf")
    assert result.returncode == 0, result.stdout
    assert calls == ["index.qmd html keep"]
    assert "No changed page declares these formats" in result.stdout


def test_an_empty_plan_renders_nothing(publish, tmp_path):
    result, calls = publish([], formats="html", per_file="pdf")
    assert result.returncode == 0, result.stdout
    assert calls == []
    assert (tmp_path / "_site/site_libs/earlier/x.js").exists()


def test_redirect_stub_renders_html_only(publish):
    result, calls = publish(["old.qmd"], formats="revealjs html")
    assert result.returncode == 0, result.stderr
    assert calls == ["old.qmd html keep"]


def test_a_failed_page_fails_the_publish(publish):
    result, _ = publish(["a.qmd", "index.qmd"], formats="html", FAIL_ON="html")
    assert result.returncode != 0


def test_full_mode_renders_the_project(publish):
    result, calls = publish(["a.qmd"], formats="html", INCREMENTAL_MODE="full")
    assert result.returncode == 0, result.stderr
    assert calls == [". html clean"]


def test_skip_project_render_is_refused(publish):
    result, calls = publish(["a.qmd"], per_file="pdf", SKIP_PROJECT_RENDER="true")
    assert result.returncode == 1
    assert "cannot be combined with skip-project-render" in result.stdout
    assert calls == []


def load(path):
    return yaml.safe_load((ROOT / path).read_text(encoding="utf-8"))


def steps_by_name(path="quarto-publish/action.yml"):
    return {step["name"]: step for step in load(path)["runs"]["steps"] if "name" in step}


def test_composite_wiring():
    steps = steps_by_name()
    restore = steps["Restore incremental render cache"]
    save = steps["Save incremental render cache"]
    # A scheduled or hand-started run renders everything.
    assert "github.event_name != 'schedule'" in restore["if"]
    assert "github.event_name != 'workflow_dispatch'" in restore["if"]
    assert restore["with"]["path"] == save["with"]["path"]
    assert restore["with"]["key"] == save["with"]["key"]
    assert "inputs.incremental == 'true'" in save["if"]
    names = list(steps)
    assert names.index("Prune frozen results of changed pages") < names.index("Plan the incremental render")
    plan = steps["Plan the incremental render"]
    assert plan["env"]["WHOLE_SITE"] == "true"
    renders = [step for step in load("quarto-publish/action.yml")["runs"]["steps"]
               if "INCREMENTAL_MODE" in step.get("env", {})]
    assert len(renders) == 2
    for step in renders:
        assert step["env"]["INCREMENTAL_MODE"] == "${{ steps.plan-incremental.outputs.mode }}"


def test_path_lists_match_the_previews():
    publish_inputs = load("quarto-publish/action.yml")["inputs"]
    preview_inputs = load("preview/action.yml")["inputs"]
    for name in ("incremental-full-render-paths", "incremental-ignore-paths", "incremental-max-pages"):
        assert publish_inputs[name]["default"] == preview_inputs[name]["default"], name


def test_workflow_forwards_the_inputs():
    document = load(".github/workflows/quarto-publish.yml")
    declared = document[True]["workflow_call"]["inputs"]
    assert declared["incremental"]["default"] is False
    step = next(s for s in document["jobs"]["build"]["steps"] if s.get("name") == "Render site")
    for name in ("incremental", "incremental-xref-index-command", "incremental-xref-index"):
        assert name in declared
        assert step["with"][name] == f"${{{{ inputs.{name} }}}}"
