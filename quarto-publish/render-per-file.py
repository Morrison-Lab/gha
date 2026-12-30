#!/usr/bin/env python3
"""Render chosen Quarto output formats one file at a time.

One `quarto render` process over a large project keeps growing in memory until
Deno hits its heap cap (Morrison-Lab/gha#1170).  Rendering each file in its
own process resets that.  A single-file render inside a project leaves the
other files' outputs and the shared site files alone, unlike a whole-project
`--to FORMAT` pass, which deletes the other formats' outputs unless
`--no-clean` is given.

Usage: render-per-file.py PROJECT_DIR OUTPUT_DIR FORMAT [FORMAT ...]
The Quarto profile, if any, is read from QUARTO_PROFILE.

`quarto inspect` resolves a nested include from the including file's directory,
and `quarto render` resolves it from the top-level file's directory.  A project
that writes nested includes through a self-symlink (`mds -> .`, as mds and pds
do) or from the page's folder (as lds does, gha#3251) therefore renders but
cannot be inspected (Morrison-Lab/gha#1214).  When `quarto inspect` fails, the input list comes from the project's `render:`
globs and a file's formats from its front matter and then the project config.
The helpers are in `per_file/`, one function per file.

A page whose front matter sets `redirect-stub: true` or `html-only: true`
renders html only
(gha#1544), so its other formats are skipped here too.

PER_FILE_SHARD, of the form `I/N`, renders only shard I of N (gha#1420):
the files that declare a wanted format are dealt out in turn, so N jobs
running the same command with I = 1 .. N render each file once between them.
A shard that is dealt no file renders nothing and succeeds.

PER_FILE_PAGES names a file listing the pages, relative to PROJECT_DIR and one
per line, that an incremental publish renders (gha#1989). Only those render,
and it is no error when none of them declares a wanted format.

PER_FILE_UNDECLARED=true renders the listed pages in a wanted format that they
do not declare too, for a preview of a site that publishes no PDF (lds#4155).
That holds for the formats in FILE_FORMATS only: slides or another html format
would overwrite the page's html. A page nobody planned for a format may not
build in it, so such a failure is a warning and does not fail the run.

PER_FILE_JOBS renders that many pages at once, each in its own copy of the
project (gha#2869). It allows only the formats in FILE_FORMATS: a page's html
is written together with files the whole site shares.
"""
import importlib.util
import os
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from per_file.file_formats import FILE_FORMATS  # noqa: E402
from per_file.front_matter_formats import front_matter_formats  # noqa: E402
from per_file.project_config import project_config  # noqa: E402
from per_file.project_inputs import project_inputs  # noqa: E402
from per_file.quarto_inspect import quarto_inspect  # noqa: E402
from per_file.render_page import render_page  # noqa: E402
from per_file.render_side_by_side import render_side_by_side  # noqa: E402
from per_file.timing_summary import timing_summary  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    "redirect_stubs", pathlib.Path(__file__).resolve().parent / "redirect-stubs.py")
redirect_stubs = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(redirect_stubs)


def main(argv):
    if len(argv) < 4:
        raise SystemExit(__doc__)
    project, output_dir, wanted = argv[1], argv[2], argv[3:]
    config = None  # read lazily: only the fallback needs it, and PyYAML
    listing = quarto_inspect(project, ".")
    if listing is not None:
        inputs = listing["files"]["input"]
    else:
        config = project_config(project)
        inputs = project_inputs(project, config)
    pages_file = os.environ.get("PER_FILE_PAGES", "").strip()
    if pages_file:
        planned = set(pathlib.Path(pages_file).read_text(encoding="utf-8").splitlines())
        inputs = [path for path in inputs if os.path.relpath(path, project) in planned]
    undeclared = bool(pages_file) and os.environ.get("PER_FILE_UNDECLARED", "").strip() == "true"
    jobs_text = os.environ.get("PER_FILE_JOBS", "").strip() or "1"
    if not jobs_text.isdigit() or int(jobs_text) < 1:
        print(f"::error::PER_FILE_JOBS must be a whole number of at least 1, got {jobs_text!r}")
        return 1
    jobs = int(jobs_text)
    if jobs > 1 and not set(wanted) <= FILE_FORMATS:
        print(f"::error::PER_FILE_JOBS renders only {', '.join(sorted(FILE_FORMATS))} side by side, "
              f"not {', '.join(sorted(set(wanted) - FILE_FORMATS))}.")
        return 1
    shard_text = os.environ.get("PER_FILE_SHARD", "").strip()
    shard, shards = 1, 1
    if shard_text:
        parts = shard_text.split("/")
        if len(parts) != 2 or not all(p.isdigit() for p in parts) \
                or not 1 <= int(parts[0]) <= int(parts[1]):
            print(f"::error::PER_FILE_SHARD must be I/N with 1 <= I <= N, got {shard_text!r}")
            return 1
        shard, shards = int(parts[0]), int(parts[1])
    failures = []
    warnings = []
    timings = []
    rendered = 0
    skipped = 0
    matched = set()
    candidates = []
    for path in sorted(inputs):
        rel = os.path.relpath(path, project)
        info = quarto_inspect(project, rel)
        if info is not None:
            have = set(info.get("formats", {}))
        else:
            config = config if config is not None else project_config(project)
            have = front_matter_formats(path, config)
        formats = [fmt for fmt in wanted
                   if fmt in have or (undeclared and fmt in FILE_FORMATS)]
        if formats:
            matched.update(formats)
            candidates.append((path, rel, formats, have))
    mine = candidates[shard - 1::shards]
    if shards > 1:
        print(f"Shard {shard}/{shards}: {len(mine)} of {len(candidates)} file(s).", flush=True)
        if candidates and not mine:
            # The composite's last step requires the output directory.
            os.makedirs(os.path.join(project, output_dir), exist_ok=True)
            print("This shard was dealt no file; nothing to render.")
            return 0
    declared = {rel: have for _, rel, _, have in mine}

    def tasks():
        nonlocal skipped
        for path, rel, formats, _ in mine:
            stub = os.path.isfile(path) and redirect_stubs.is_stub(path)
            kept = [fmt for fmt in formats if fmt == "html" or not stub]
            for fmt in formats:
                if fmt not in kept:
                    print(f"Skipping {rel} --to {fmt}: it is a redirect stub.", flush=True)
                    skipped += 1
            if kept:
                yield rel, kept

    if jobs > 1:
        pages = render_side_by_side(project, output_dir, list(tasks()), jobs)
    else:
        pages = ((rel, render_page(project, output_dir, rel, formats)) for rel, formats in tasks())
    for rel, results in pages:
        for fmt, seconds, code, _ in results:
            timings.append((rel, fmt, seconds))
            rendered += 1
            if code != 0:
                if fmt in declared[rel]:
                    failures.append(f"{rel} ({fmt})")
                else:
                    warnings.append(f"{rel} ({fmt}, exit {code})")
    print(f"Rendered {rendered} file/format pairs, each in its own process.")
    if timings:
        summary = timing_summary(timings)
        print(summary)
        summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
        if summary_path:
            with open(summary_path, "a", encoding="utf-8") as handle:
                handle.write(summary)
    if rendered == 0 and skipped and matched == set(wanted):
        print(f"Skipped {skipped} redirect-stub render(s); nothing else matched.")
        return 0
    if rendered == 0 and pages_file:
        print("No changed page declares these formats; nothing to render.")
        return 0
    if rendered == 0:
        print("::error::per-file-formats matched no file; check the format names.")
        return 1
    for item in warnings:
        # Say that the render failed: "does not declare" alone read as the
        # cause and hid a missing LaTeX package (gha#2872).
        print(
            f"::warning::{item} failed to render; the log above gives the cause. "
            "It warns rather than fails because the page does not declare that format."
        )
    if failures:
        for item in failures:
            print(f"::error::per-file render failed: {item}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
