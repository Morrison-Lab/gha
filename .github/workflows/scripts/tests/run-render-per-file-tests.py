#!/usr/bin/env python3
"""Tests for quarto-publish/render-per-file.py, using a fake `quarto` on PATH.

Usage:
    python3 run-render-per-file-tests.py
"""
import json
import os
import pathlib
import stat
import subprocess
import sys
import tempfile

REPO_ROOT = pathlib.Path(__file__).resolve().parents[4]
SCRIPT = REPO_ROOT / "quarto-publish" / "render-per-file.py"

FAKE_QUARTO = """#!/usr/bin/env python3
import json, os, sys
args = sys.argv[1:]
log = os.environ["FAKE_QUARTO_LOG"]
if args[0] == "inspect":
    if os.environ.get("FAKE_QUARTO_INSPECT_FAIL"):
        sys.stderr.write(os.environ["FAKE_QUARTO_STDERR"] + "\\n")
        sys.exit(1)
    if args[1] == ".":
        files = [os.path.join(os.getcwd(), n) for n in ("a.qmd", "b.qmd", "c.qmd")]
        print(json.dumps({"files": {"input": files}}))
    else:
        formats = {"c.qmd": {"html": {}}}.get(args[1], {"html": {}, "pdf": {}})
        print(json.dumps({"formats": formats}))
else:
    with open(log, "a") as f:
        f.write(" ".join(args) + "\\n")
    sys.exit(1 if os.environ.get("FAKE_QUARTO_FAIL") in args else 0)
"""


def run(formats, fail_on="", inspect_fails=False, files=None, config="",
        extra_configs=None, links=None, listed=None,
        stderr="ERROR: NotFound: readfile self/sub/self/sub/x.qmd"):
    with tempfile.TemporaryDirectory() as tmp:
        tmp = pathlib.Path(tmp)
        fake = tmp / "bin" / "quarto"
        fake.parent.mkdir()
        fake.write_text(FAKE_QUARTO, encoding="utf-8")
        fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
        project = tmp / "proj"
        project.mkdir()
        for name, text in (files or {}).items():
            path = project / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        if config:
            (project / "_quarto.yml").write_text(config, encoding="utf-8")
        for name, text in (extra_configs or {}).items():
            (project / name).write_text(text, encoding="utf-8")
        for name, target in (links or {}).items():
            (project / name).symlink_to(target)
        log = tmp / "log.txt"
        env = dict(
            os.environ,
            PATH=f"{fake.parent}{os.pathsep}{os.environ['PATH']}",
            FAKE_QUARTO_LOG=str(log),
            FAKE_QUARTO_FAIL=fail_on,
            FAKE_QUARTO_INSPECT_FAIL="1" if inspect_fails else "",
            FAKE_QUARTO_STDERR=stderr.replace("PROJECT", str(project)),
        )
        if listed is not None:
            pages = tmp / "pages.txt"
            pages.write_text("".join(f"{page}\n" for page in listed), encoding="utf-8")
            env.update(PER_FILE_PAGES=str(pages), PER_FILE_UNDECLARED="true")
        result = subprocess.run(
            [sys.executable, str(SCRIPT), str(project), "_site", *formats],
            env=env, capture_output=True, text=True, check=False,
        )
        calls = log.read_text(encoding="utf-8").splitlines() if log.exists() else []
        return result.returncode, calls, result.stdout


def main():
    errors = []

    code, calls, _ = run(["pdf"])
    expected = ["render a.qmd --to pdf --output-dir _site",
                "render b.qmd --to pdf --output-dir _site"]
    if code != 0 or calls != expected:
        errors.append(f"pdf: renders only files that declare it, got {code} {calls}")

    code, calls, out = run(["pdf"])
    if "Per-file render times" not in out or "| pdf | 2 |" not in out:
        errors.append(f"the run must end with a timing table by format, got {out}")
    if "Rendered a.qmd --to pdf in " not in out:
        errors.append("each render must log how long it took")

    code, calls, _ = run(["nonesuch"])
    if code == 0 or calls:
        errors.append("an unmatched format must fail, not pass vacuously")

    # A preview of listed pages (lds#4155): c.qmd declares html only. It still
    # builds a pdf, but no slides, which would overwrite its html.
    code, calls, _ = run(["pdf", "revealjs", "slidy"], listed=["a.qmd", "c.qmd"])
    expected = ["render a.qmd --to pdf --output-dir _site",
                "render c.qmd --to pdf --output-dir _site"]
    if code != 0 or calls != expected:
        errors.append(f"listed pages render in an undeclared format, got {code} {calls}")

    # A page that never declared the format may fail in it; a declared one may not.
    code, calls, out = run(["pdf"], fail_on="c.qmd", listed=["c.qmd", "a.qmd"])
    if code != 0 or len(calls) != 2 or "::warning::c.qmd (pdf, exit 1) failed to render" not in out:
        errors.append(f"an undeclared format's failure must only warn, got {code} {calls} {out}")
    # The warning must say the render failed, not that the page does not
    # declare the format, which read as the cause (gha#2872).
    if "does not declare that format." in out and "failed to render" not in out:
        errors.append(f"an undeclared format's warning must say the render failed, got {out}")
    code, calls, _ = run(["pdf"], fail_on="a.qmd", listed=["c.qmd", "a.qmd"])
    if code == 0 or len(calls) != 2:
        errors.append(f"a declared format's failure must fail a listed run, got {code} {calls}")

    code, calls, _ = run(["pdf"], fail_on="a.qmd")
    if code == 0 or len(calls) != 2:
        errors.append(f"a failed file fails the run but the rest still render: {code} {calls}")

    # `quarto inspect` fails on self-symlink includes (gha#1214): fall back to the
    # render globs for the files and to the front matter for the formats.
    files = {
        "a.qmd": "---\ntitle: A\nformat:\n  html: default\n  pdf: default\n---\n",
        "b.qmd": "---\ntitle: B\nformat:\n  html: default\n---\n",
        "c.qmd": "---\ntitle: C\n---\n",
        "skip.qmd": "---\ntitle: S\nformat: pdf\n---\n",
        "_part.qmd": "---\nformat: pdf\n---\n",
        "sub/d.qmd": "---\ntitle: D\nformat: [html, pdf]\n---\n",
    }
    config = ("project:\n  render:\n    - '*.qmd'\n    - 'sub/*.qmd'\n"
              "    - '!skip.qmd'\nformat:\n  pdf: default\n")
    code, calls, out = run(["pdf"], inspect_fails=True, files=files, config=config)
    expected = ["render a.qmd --to pdf --output-dir _site",
                "render c.qmd --to pdf --output-dir _site",
                "render sub/d.qmd --to pdf --output-dir _site"]
    if code != 0 or calls != expected:
        errors.append(f"inspect failure: render-list fallback, got {code} {calls}")
    if "readfile self/sub" not in out:
        errors.append("a failed quarto inspect must show its stderr")

    # The self-symlink failure is expected, so it is no warning (gha#2239). Any
    # other failure still is: a file missing at both paths, a link that leads
    # elsewhere, no such link, a second missing file, or another error.
    esc = chr(27)
    doubled = "readfile 'PROJECT/self/sub/self/sub/x.qmd'"
    note = f"{esc}[91mERROR: NotFound: No such file or directory (os error 2): {doubled}{esc}[39m"
    page = {"a.qmd": "---\nformat: pdf\n---\n", "sub/x.qmd": "x\n", "other/y.qmd": "y\n"}
    for name, links, stderr, warns in (
        ("self-symlink", {"self": "."}, note, False),
        ("relative path", {"self": "."}, "ERROR: readfile self/sub/self/sub/x.qmd", False),
        ("missing file", {"self": "."}, note.replace("x.qmd", "gone.qmd"), True),
        ("link elsewhere", {"self": "other"}, note, True),
        ("symlink loop", {"loop": "loop"}, note, True),
        ("no link", {}, note, True),
        ("two files", {"self": "."}, note + "\nERROR: readfile 'PROJECT/gone.qmd'", True),
        ("other error", {"self": "."}, "ERROR: YAMLError: bad front matter", True),
    ):
        code, calls, out = run(["pdf"], inspect_fails=True, files=page, links=links, stderr=stderr,
                               config="project:\n  render: ['*.qmd']\n")
        if code != 0 or calls != ["render a.qmd --to pdf --output-dir _site"]:
            errors.append(f"inspect failure ({name}): fallback must render a.qmd, got {code} {calls}")
        if ("::warning::" in out) != warns:
            errors.append(f"inspect failure ({name}): warning expected: {warns}, got {out}")
        if "quarto inspect a.qmd failed" not in out:
            errors.append(f"inspect failure ({name}): the log must say so, got {out}")

    # An include that a subfile writes from the page's folder fails only
    # `quarto inspect`, so it is no warning either (gha#3251). One that the
    # render could not resolve still is: a file missing there too, a folder that
    # holds no page, a mistyped folder, an include written from the project root
    # without its leading slash, or a second file that is missing.
    nested = {"a.qmd": "---\nformat: pdf\n---\n", "ch/p.qmd": "p\n",
              "ch/_s/t/_x.qmd": "x\n", "ch/_s/u/_y.qmd": "y\n"}
    note = "ERROR: NotFound: readfile 'PROJECT/ch/_s/t/_s/u/_y.qmd'"
    no_page = {name: text for name, text in nested.items() if name != "ch/p.qmd"}
    no_page["ch/_q.qmd"] = "q\n"
    for name, files, stderr, warns in (
        ("page-relative", nested, note, False),
        ("page-relative, missing file", nested, note.replace("_y", "_gone"), True),
        ("page-relative, no page", no_page, note, True),
        ("page-relative, mistyped folder", nested,
         "ERROR: readfile 'PROJECT/ch/_s/t/typo/p.qmd'", True),
        ("page-relative, page name in a subfile folder", {**nested, "ch/_s/z.qmd": "z\n"},
         note, False),
        ("root-relative without a slash", nested,
         "ERROR: readfile 'PROJECT/ch/_s/t/ch/_s/u/_y.qmd'", True),
        ("outside the project", nested, "ERROR: readfile '/nonesuch/_y.qmd'", True),
        ("page-relative, two files", nested, note + "\nERROR: readfile 'PROJECT/gone.qmd'", True),
    ):
        code, calls, out = run(["pdf"], inspect_fails=True, files=files, stderr=stderr,
                               config="project:\n  render: ['*.qmd']\n")
        if code != 0 or calls != ["render a.qmd --to pdf --output-dir _site"]:
            errors.append(f"inspect failure ({name}): fallback must render a.qmd, got {code} {calls}")
        if ("::warning::" in out) != warns:
            errors.append(f"inspect failure ({name}): warning expected: {warns}, got {out}")

    # With QUARTO_PROFILE unset, the `profile: default:` of _quarto.yml applies, so
    # the website profile's `!references.qmd` keeps that page out (mds, gha#1214).
    code, calls, out = run(
        ["pdf"], inspect_fails=True,
        files={"a.qmd": "---\nformat: pdf\n---\n",
               "references.qmd": "---\nformat: pdf\n---\n"},
        config="profile:\n  default: website\nformat:\n  pdf: default\n",
        extra_configs={"_quarto-website.yml":
                       "project:\n  render:\n    - '*.qmd'\n    - '!references.qmd'\n"})
    if code != 0 or calls != ["render a.qmd --to pdf --output-dir _site"]:
        errors.append(f"default profile must apply to the fallback, got {code} {calls}")

    # A redirect stub renders html only (gha#1544), even when it declares pdf.
    code, calls, out = run(
        ["pdf", "html"], inspect_fails=True,
        files={"a.qmd": "---\nformat: [html, pdf]\n---\n",
               "s.qmd": "---\nredirect-stub: true\nformat: [html, pdf]\n---\n"},
        config="format:\n  pdf: default\n")
    expected = ["render a.qmd --to pdf --output-dir _site",
                "render a.qmd --to html --output-dir _site",
                "render s.qmd --to html --output-dir _site"]
    if code != 0 or calls != expected:
        errors.append(f"a redirect stub must skip its pdf render, got {code} {calls}")
    if "Skipping s.qmd --to pdf" not in out:
        errors.append("a skipped stub render must say so in the log")

    # When every match is a skipped stub, the run passes.
    stub_only = {"s.qmd": "---\nredirect-stub: true\nformat: [html, pdf]\n---\n"}
    code, calls, out = run(["pdf"], inspect_fails=True, files=stub_only,
                           config="format:\n  pdf: default\n")
    if code != 0 or calls or "matched no file" in out:
        errors.append(f"a stub-only per-file run must pass, got {code} {calls} {out}")

    # A skipped stub must not hide a format name that matched nothing.
    code, calls, out = run(["pdf", "docxx"], inspect_fails=True, files=stub_only,
                           config="format:\n  pdf: default\n")
    if code == 0 or "matched no file" not in out:
        errors.append(f"a mistyped format beside a skipped stub must fail, got {code} {out}")

    # A working `quarto inspect` must not need PyYAML (a runner image may lack it).
    with tempfile.TemporaryDirectory() as blocker:
        pathlib.Path(blocker, "yaml.py").write_text(
            "raise ImportError('PyYAML is not installed')\n", encoding="utf-8")
        os.environ["PYTHONPATH"] = blocker
        try:
            code, calls, out = run(["pdf"], config="format:\n  pdf: default\n")
        finally:
            del os.environ["PYTHONPATH"]
    if code != 0 or len(calls) != 2:
        errors.append(f"a working inspect must not import PyYAML, got {code} {calls} {out}")

    if errors:
        print("\n".join(errors))
        return 1
    print("render-per-file tests passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
