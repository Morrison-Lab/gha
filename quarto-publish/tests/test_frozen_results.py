"""The slides never leave their frozen result under a page's html (gha#2540).

Quarto files a frozen result by output extension, so html and revealjs share
`execute-results/html.json`. The stub `quarto` follows the two rules measured
with Quarto 1.8.25: a project render reuses a frozen result and executes a page
only without one, and a one-page render always executes and overwrites it. It
writes the format's name as the result, so a test reads who froze the page.
"""

import json
import os
import pathlib
import stat
import subprocess

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]

STUB_QUARTO = r"""#!/usr/bin/env python3
import json, os, pathlib, sys
args = sys.argv[1:]
declared = json.loads(os.environ["PAGES"])
if args[0] == "inspect":
    target = args[1]
    if target.endswith(".qmd"):
        print(json.dumps({"formats": {f: {} for f in declared[target]}}))
    else:
        files = [os.path.abspath(p) for p in declared]
        print(json.dumps({"files": {"input": files}, "config": {"format": {"html": {}}}}))
    sys.exit(0)
fmt = args[args.index("--to") + 1]
page = args[1] if args[1].endswith(".qmd") else None
kind = "tex" if fmt == "pdf" else "html"
for name in [page] if page else declared:
    result = pathlib.Path("_freeze", name[:-4], "execute-results", kind + ".json")
    if page or not result.exists():
        result.parent.mkdir(parents=True, exist_ok=True)
        result.write_text(json.dumps(fmt))
    site = pathlib.Path("_site", name[:-4] + "." + fmt)
    site.parent.mkdir(parents=True, exist_ok=True)
    site.write_text(json.loads(result.read_text()))
if fmt == "revealjs" and os.environ.get("SLIDES_FAIL_AFTER_FREEZE"):
    sys.exit(3)
"""

BOTH = {"index.qmd": ["html", "revealjs"], "sub/a.qmd": ["html", "revealjs"]}


def render(tmp_path, script, pages, formats, per_file="", **env):
    """Run SCRIPT's render over PAGES with the stub; return the result."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    quarto = bin_dir / "quarto"
    quarto.write_text(STUB_QUARTO, encoding="utf-8")
    quarto.chmod(quarto.stat().st_mode | stat.S_IXUSR)
    for name in pages:
        page = tmp_path / name
        page.parent.mkdir(parents=True, exist_ok=True)
        page.write_text("---\ntitle: x\n---\n", encoding="utf-8")
    (tmp_path / "_quarto.yml").write_text("project:\n  type: website\n", encoding="utf-8")
    full_env = {
        **os.environ,
        "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
        "PAGES": json.dumps(pages),
        "PROJECT_PATH": ".",
        "OUTPUT_DIR": "_site",
        "FORMATS": formats,
        "PER_FILE_FORMATS": per_file,
        "PER_FILE_SCRIPT": str(ROOT / "quarto-publish" / "render-per-file.py"),
        "REDIRECT_STUBS_SCRIPT": str(ROOT / "quarto-publish" / "redirect-stubs.py"),
        "SETUP_JULIA": "false",
        "FAIL_ON_WARN": "false",
        "SKIP_DOCX": "true",
        "DOCX_TRACKED_CHANGES": "false",
        "TINYTEX": "false",
        "HAS_LABEL_PDF": "false",
        "HAS_LABEL_DOCX": "false",
        "HAS_LABEL_REVEALJS": "true",
        **env,
    }
    return subprocess.run(["bash", str(ROOT / script / "render-site.sh")], cwd=tmp_path,
                          env=full_env, capture_output=True, text=True)


def frozen(tmp_path, name, kind="html"):
    """The format that froze page NAME, or None."""
    path = tmp_path / "_freeze" / name / "execute-results" / f"{kind}.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


# Each way a full render can run the slides: the empty `formats` case is the
# `preview:revealjs` label, which only a preview reads.
@pytest.mark.parametrize("script, formats, per_file", [
    ("preview", "", ""),
    ("preview", "revealjs html", ""),
    ("preview", "html", "revealjs"),
    ("preview", "html revealjs", ""),
    ("quarto-publish", "revealjs html", ""),
    ("quarto-publish", "revealjs pdf html", ""),
    ("quarto-publish", "html", "revealjs"),
    ("quarto-publish", "pdf", "html revealjs"),
    ("quarto-publish", "html revealjs", ""),
])
def test_the_html_result_is_the_one_frozen(tmp_path, script, formats, per_file):
    result = render(tmp_path, script, BOTH, formats, per_file)
    assert result.returncode == 0, result.stdout + result.stderr
    for name in ("index", "sub/a"):
        assert frozen(tmp_path, name) == "html"
        assert (tmp_path / "_site" / f"{name}.html").read_text(encoding="utf-8") == "html"
        assert (tmp_path / "_site" / f"{name}.revealjs").exists()
        if "pdf" in formats:
            assert frozen(tmp_path, name, "tex") == "pdf"


@pytest.mark.parametrize("formats, per_file", [("revealjs html", ""), ("pdf", "revealjs")])
def test_a_restored_html_result_survives_the_slides(tmp_path, formats, per_file):
    old = tmp_path / "_freeze" / "index" / "execute-results" / "html.json"
    old.parent.mkdir(parents=True)
    old.write_text('"cached"', encoding="utf-8")
    figure = tmp_path / "_freeze" / "index" / "figure-html" / "x.svg"
    figure.parent.mkdir()
    figure.write_text("<svg/>", encoding="utf-8")
    result = render(tmp_path, "quarto-publish", BOTH, formats, per_file)
    assert result.returncode == 0, result.stdout + result.stderr
    assert frozen(tmp_path, "index") == "cached"
    assert figure.exists()


def test_slides_with_no_html_in_the_render_keep_nothing_in_its_place(tmp_path):
    result = render(tmp_path, "quarto-publish", BOTH, "pdf", "revealjs")
    assert result.returncode == 0, result.stdout + result.stderr
    assert frozen(tmp_path, "index") is None
    assert frozen(tmp_path, "index", "tex") == "pdf"


@pytest.mark.parametrize("script", ["preview", "quarto-publish"])
def test_a_page_that_declares_only_slides_keeps_its_html_result(tmp_path, script):
    # `--to html` on the project renders this page too, and freezes it with code.
    pages = {**BOTH, "only.qmd": ["revealjs"]}
    result = render(tmp_path, script, pages, "html", "revealjs")
    assert result.returncode == 0, result.stdout + result.stderr
    assert (tmp_path / "_site" / "only.revealjs").exists()
    assert frozen(tmp_path, "only") == "html"


def test_slides_before_an_html_extension_format_do_not_freeze_its_result(tmp_path):
    result = render(tmp_path, "quarto-publish", BOTH, "revealjs acm-html")
    assert result.returncode == 0, result.stdout + result.stderr
    assert frozen(tmp_path, "index") == "acm-html"


@pytest.mark.parametrize("script", ["preview", "quarto-publish"])
@pytest.mark.parametrize("formats, per_file", [("revealjs html", ""), ("html", "revealjs")])
def test_a_failed_slides_render_leaves_no_slides_result(tmp_path, script, formats, per_file):
    # `freeze-cache-save-on-failure` saves `_freeze` even then.
    result = render(tmp_path, script, BOTH, formats, per_file, SLIDES_FAIL_AFTER_FREEZE="1")
    assert result.returncode != 0
    assert frozen(tmp_path, "index") == (None if per_file == "" else "html")
