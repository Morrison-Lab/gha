"""Run the composite's "Render Quarto site" script against a stub `quarto`.

The stub records each `quarto render` call, so these cases pin which formats
the preview renders for a given combination of inputs and labels -- in
particular that `docx-tracked-changes: true` keeps docx in the render even
under the default `skip-docx: true` (gha#1059), since the tracked-changes
step has nothing to compare without it.
"""

import os
import pathlib
import shutil
import stat
import subprocess

import pytest
import yaml

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
RENDER_STEP = "Render Quarto site"

STUB_QUARTO = """#!/usr/bin/env bash
set -euo pipefail
if [ "$1" = "inspect" ]; then
  printf '%s\\n' '{"config": {"format": {"html": {}, "docx": {}}}}'
  exit 0
fi
printf '%s\\n' "$*" >> "$QUARTO_CALLS"
"""


@pytest.fixture(scope="module")
def render_script():
    action = yaml.safe_load((REPO_ROOT / "preview" / "action.yml").read_text(encoding="utf-8"))
    steps = [s for s in action["runs"]["steps"] if s.get("name") == RENDER_STEP]
    assert len(steps) == 1, f"expected exactly one {RENDER_STEP!r} step"
    assert steps[0]["env"]["RENDER_SCRIPT"] == "${{ github.action_path }}/render-site.sh"
    return (REPO_ROOT / "preview" / "render-site.sh").read_text(encoding="utf-8")


def run_render(tmp_path, script, stub=STUB_QUARTO, **env):
    if shutil.which("jq") is None:
        pytest.skip("jq is required by the render script")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    quarto = bin_dir / "quarto"
    quarto.write_text(stub, encoding="utf-8")
    quarto.chmod(quarto.stat().st_mode | stat.S_IXUSR)
    calls = tmp_path / "calls.txt"
    full_env = {
        **os.environ,
        "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
        "QUARTO_CALLS": str(calls),
        "PROJECT_PATH": ".",
        "RENDER_PROFILE": "",
        "OUTPUT_DIR": "_site",
        "FORMATS": "",
        "SKIP_DOCX": "true",
        "DOCX_TRACKED_CHANGES": "false",
        "TINYTEX": "false",
        "HAS_LABEL_PDF": "false",
        "HAS_LABEL_DOCX": "false",
        "HAS_LABEL_REVEALJS": "false",
        "SETUP_JULIA": "false",
        "REDIRECT_STUBS_SCRIPT": str(
            REPO_ROOT / "quarto-publish" / "redirect-stubs.py"),
        **env,
    }
    result = subprocess.run(
        ["bash", "-c", script],
        cwd=tmp_path,
        env=full_env,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    renders = calls.read_text(encoding="utf-8").splitlines() if calls.exists() else []
    return renders, result.stdout


def to_formats(renders):
    """The `--to` value of each render call, or None for a bare render."""
    formats = []
    for line in renders:
        words = line.split()
        formats.append(words[words.index("--to") + 1] if "--to" in words else None)
    return formats


NOTICE = "docx-tracked-changes is on"


def test_empty_formats_render_html_only(tmp_path, render_script):
    renders, stdout = run_render(tmp_path, render_script)
    assert to_formats(renders) == ["html"]
    assert NOTICE not in stdout


def test_empty_formats_add_docx_for_tracked_changes(tmp_path, render_script):
    renders, stdout = run_render(tmp_path, render_script, DOCX_TRACKED_CHANGES="true")
    assert to_formats(renders) == ["docx", "html"]
    assert NOTICE in stdout


def test_default_formats_keep_docx_for_tracked_changes(tmp_path, render_script):
    renders, stdout = run_render(
        tmp_path, render_script, FORMATS="default", DOCX_TRACKED_CHANGES="true"
    )
    # A bare render, so every declared format, docx included, is rendered
    # (gha#1061); tracked changes changes nothing here, so no notice.
    assert to_formats(renders) == [None]
    assert NOTICE not in stdout


def test_explicit_formats_skip_docx(tmp_path, render_script):
    renders, _ = run_render(tmp_path, render_script, FORMATS="html docx")
    assert to_formats(renders) == ["html"]


def test_explicit_formats_keep_docx_for_tracked_changes(tmp_path, render_script):
    renders, stdout = run_render(
        tmp_path, render_script, FORMATS="html docx", DOCX_TRACKED_CHANGES="true"
    )
    assert to_formats(renders) == ["html", "docx"]
    assert NOTICE in stdout


def test_explicit_formats_without_docx_stay_as_written(tmp_path, render_script):
    renders, stdout = run_render(
        tmp_path, render_script, FORMATS="html pdf", DOCX_TRACKED_CHANGES="true"
    )
    assert to_formats(renders) == ["html", "pdf"]
    assert NOTICE not in stdout


def test_no_notice_when_skip_docx_already_off(tmp_path, render_script):
    renders, stdout = run_render(
        tmp_path,
        render_script,
        FORMATS="html docx",
        SKIP_DOCX="false",
        DOCX_TRACKED_CHANGES="true",
    )
    assert to_formats(renders) == ["html", "docx"]
    assert NOTICE not in stdout


def test_incremental_plan_renders_each_page_without_cleaning(tmp_path, render_script):
    pages = tmp_path / "pages.txt"
    pages.write_text("chapters/a.qmd\nchapters/b.qmd\n", encoding="utf-8")
    renders, _ = run_render(
        tmp_path, render_script, FORMATS="default",
        INCREMENTAL_MODE="incremental", INCREMENTAL_PAGES=str(pages),
    )
    assert [line.split()[0:2] for line in renders] == [
        ["render", "./chapters/a.qmd"], ["render", "./chapters/b.qmd"],
    ]


# Like Quarto, every render writes the page's frozen result to one file that
# html and revealjs share.
FREEZING_QUARTO = STUB_QUARTO + """
target="${2%.qmd}"
mkdir -p "_freeze/$target/execute-results"
touch "_freeze/$target/execute-results/html.json"
"""


def test_incremental_render_leaves_no_frozen_result(tmp_path, render_script):
    """A one-page render's frozen result may be the slides', without code."""
    kept = tmp_path / "_freeze" / "chapters" / "kept" / "execute-results"
    kept.mkdir(parents=True)
    pages = tmp_path / "pages.txt"
    pages.write_text("chapters/a.qmd\nchapters/b.qmd", encoding="utf-8")
    run_render(
        tmp_path, render_script, stub=FREEZING_QUARTO, FORMATS="default",
        INCREMENTAL_MODE="incremental", INCREMENTAL_PAGES=str(pages),
    )
    frozen = sorted(p.name for p in (tmp_path / "_freeze" / "chapters").iterdir())
    assert frozen == ["kept"]


def test_preview_and_publish_share_the_incremental_cache_prefix():
    prefix = "quarto-incremental-v2-${{ runner.os }}-"
    for action, uses in (("preview", 4), ("quarto-publish", 4)):
        text = (REPO_ROOT / action / "action.yml").read_text(encoding="utf-8")
        assert text.count(prefix) == uses
        assert text.count("quarto-incremental-${{") == 0


def test_full_plan_renders_the_project(tmp_path, render_script):
    renders, _ = run_render(
        tmp_path, render_script, FORMATS="default", INCREMENTAL_MODE="full",
    )
    assert [line.split()[0:2] for line in renders] == [["render", "."]]


def stub_per_file(tmp_path):
    """A stand-in for render-per-file.py that records its arguments."""
    script = tmp_path / "per-file.py"
    record = tmp_path / "per-file-calls.txt"
    script.write_text(
        "import os, sys\n"
        f"open({str(record)!r}, 'a').write("
        "os.environ.get('QUARTO_PROFILE', '') + '|' + ' '.join(sys.argv[1:]) + '\\n')\n",
        encoding="utf-8",
    )
    return script, record


def per_file_calls(record):
    return record.read_text(encoding="utf-8").splitlines() if record.exists() else []


def test_per_file_pdf_runs_after_the_project_render_when_labelled(tmp_path, render_script):
    script, record = stub_per_file(tmp_path)
    renders, _ = run_render(
        tmp_path, render_script, FORMATS="html", PER_FILE_FORMATS="pdf",
        PER_FILE_SCRIPT=str(script), HAS_LABEL_PDF="true", RENDER_PROFILE="website",
    )
    assert to_formats(renders) == ["html"]
    assert per_file_calls(record) == ["website|. _site pdf"]


def test_per_file_pdf_is_skipped_without_its_label(tmp_path, render_script):
    script, record = stub_per_file(tmp_path)
    renders, stdout = run_render(
        tmp_path, render_script, FORMATS="html", PER_FILE_FORMATS="pdf",
        PER_FILE_SCRIPT=str(script),
    )
    assert to_formats(renders) == ["html"]
    assert per_file_calls(record) == []
    assert "Skipping the per-file pdf render" in stdout


def test_per_file_formats_without_a_label_when_the_caller_asks(tmp_path, render_script):
    script, record = stub_per_file(tmp_path)
    run_render(
        tmp_path, render_script, FORMATS="html", PER_FILE_FORMATS="pdf revealjs docx",
        PER_FILE_SCRIPT=str(script), PER_FILE_WITHOUT_LABEL="true",
    )
    # docx still follows skip-docx.
    assert per_file_calls(record) == ["|. _site pdf revealjs"]


def test_a_per_file_part_renders_only_the_per_file_formats(tmp_path, render_script):
    # gha#2907: under parallel-formats, other jobs render the whole project.
    script, record = stub_per_file(tmp_path)
    renders, _ = run_render(
        tmp_path, render_script, SKIP_PROJECT_RENDER="true", PER_FILE_FORMATS="pdf",
        PER_FILE_SCRIPT=str(script), PER_FILE_WITHOUT_LABEL="true",
    )
    assert renders == []
    assert per_file_calls(record) == ["|. _site pdf"]
    # The staging step copies this directory even when no page has the format.
    assert (tmp_path / "_site").is_dir()


def test_per_file_docx_follows_skip_docx(tmp_path, render_script):
    script, record = stub_per_file(tmp_path)
    run_render(
        tmp_path, render_script, FORMATS="html", PER_FILE_FORMATS="docx pdf",
        PER_FILE_SCRIPT=str(script), SKIP_DOCX="false",
    )
    assert per_file_calls(record) == ["|. _site docx"]


def test_incremental_plan_renders_per_file_formats_per_page(tmp_path, render_script):
    script, record = stub_per_file(tmp_path)
    pages = tmp_path / "pages.txt"
    pages.write_text("chapters/a.qmd\n", encoding="utf-8")
    renders, _ = run_render(
        tmp_path, render_script, FORMATS="html", PER_FILE_FORMATS="pdf",
        PER_FILE_SCRIPT=str(script), HAS_LABEL_PDF="true",
        INCREMENTAL_MODE="incremental", INCREMENTAL_PAGES=str(pages),
    )
    assert [line.split()[1] for line in renders] == ["./chapters/a.qmd"] * 2
    assert to_formats(renders) == ["html", "pdf"]
    assert "--no-clean" in renders[1].split()
    assert per_file_calls(record) == []


def listed_pages(tmp_path):
    listed = tmp_path / "listed.txt"
    listed.write_text("chapters/a.qmd\nchapters/sample.qmd\n", encoding="utf-8")
    return str(listed)


def test_listed_pages_reach_the_per_file_script(tmp_path, render_script):
    script, record = stub_per_file(tmp_path)
    renders, _ = run_render(
        tmp_path, render_script, FORMATS="default", PER_FILE_FORMATS="pdf",
        PER_FILE_SCRIPT=str(script), HAS_LABEL_PDF="true",
        PER_FILE_PAGES=listed_pages(tmp_path),
    )
    assert to_formats(renders) == [None]
    assert per_file_calls(record) == ["|. _site pdf"]


def test_listed_pages_need_the_label(tmp_path, render_script):
    script, record = stub_per_file(tmp_path)
    renders, _ = run_render(
        tmp_path, render_script, FORMATS="default", PER_FILE_FORMATS="pdf",
        PER_FILE_SCRIPT=str(script), PER_FILE_PAGES=listed_pages(tmp_path),
    )
    assert to_formats(renders) == [None]
    assert per_file_calls(record) == []


@pytest.mark.parametrize("stale", ["", "chapters/a.qmd\n"])
def test_listed_pages_render_once_after_the_incremental_pages(tmp_path, render_script, stale):
    """A label added with no new commit leaves the incremental plan empty."""
    script, record = stub_per_file(tmp_path)
    pages = tmp_path / "pages.txt"
    pages.write_text(stale, encoding="utf-8")
    renders, _ = run_render(
        tmp_path, render_script, FORMATS="html", PER_FILE_FORMATS="pdf",
        PER_FILE_SCRIPT=str(script), HAS_LABEL_PDF="true", INCREMENTAL_MODE="incremental",
        INCREMENTAL_PAGES=str(pages), PER_FILE_PAGES=listed_pages(tmp_path),
    )
    assert to_formats(renders) == ["html"] * bool(stale)
    assert per_file_calls(record) == ["|. _site pdf"]


# Like Quarto, each format's render writes its own libraries under
# `site_libs` and deletes the ones it does not use.
PRUNING_QUARTO = STUB_QUARTO + """
for arg in "$@"; do
  case "$arg" in
    html) keep=bootstrap; drop=revealjs ;;
    revealjs) keep=revealjs; drop=bootstrap ;;
  esac
done
mkdir -p "_site/site_libs/$keep"
touch "_site/site_libs/$keep/lib.js"
rm -rf "_site/site_libs/$drop"
"""


def site_libs(tmp_path):
    return sorted(p.name for p in (tmp_path / "_site" / "site_libs").iterdir())


def test_every_format_keeps_its_site_libs(tmp_path, render_script):
    renders, _ = run_render(
        tmp_path, render_script, stub=PRUNING_QUARTO, FORMATS="html revealjs",
    )
    assert to_formats(renders) == ["html", "revealjs"]
    assert site_libs(tmp_path) == ["bootstrap", "revealjs"]


def test_incremental_render_keeps_the_deployed_site_libs(tmp_path, render_script):
    deployed = tmp_path / "_site" / "site_libs" / "quarto-html"
    deployed.mkdir(parents=True)
    (deployed / "quarto.js").write_text("", encoding="utf-8")
    pages = tmp_path / "pages.txt"
    pages.write_text("a.qmd\n", encoding="utf-8")
    run_render(
        tmp_path, render_script, stub=PRUNING_QUARTO + 'rm -rf _site/site_libs/quarto-html\n',
        FORMATS="html revealjs",
        INCREMENTAL_MODE="incremental", INCREMENTAL_PAGES=str(pages),
    )
    assert site_libs(tmp_path) == ["bootstrap", "quarto-html", "revealjs"]


FINGERPRINT = REPO_ROOT / "preview" / "freeze-fingerprint.sh"


def fingerprint(directory):
    result = subprocess.run(
        ["bash", str(FINGERPRINT)], capture_output=True, text=True, check=True,
        env={**os.environ, "FREEZE_DIR": str(directory)},
    )
    return result.stdout.strip()


def test_freeze_fingerprint_tracks_changes(tmp_path):
    freeze = tmp_path / "_freeze"
    (freeze / "chapters" / "a").mkdir(parents=True)
    page = freeze / "chapters" / "a" / "html.json"
    page.write_text("{}", encoding="utf-8")
    first = fingerprint(freeze)
    assert fingerprint(freeze) == first
    page.write_text('{"x": 1}', encoding="utf-8")
    second = fingerprint(freeze)
    assert second != first
    page.unlink()
    assert fingerprint(freeze) != second
    assert fingerprint(tmp_path / "missing") == fingerprint(tmp_path / "also-missing")
