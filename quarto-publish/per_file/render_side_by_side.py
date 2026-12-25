"""Render pages in several Quarto processes at once, each in its own project copy."""
import os
import pathlib
import queue
from concurrent.futures import ThreadPoolExecutor

from per_file.collect_from_copy import collect_from_copy
from per_file.first_failure_summary import first_failure_summary
from per_file.project_copies import project_copies
from per_file.render_page import render_page

# Inside each copy, so that an output directory outside the project is not shared.
COPY_OUTPUT = "_render-copy-output"


def render_side_by_side(project, output_dir, tasks, jobs):
    """Yield (page, results) for each (page, formats) in TASKS, as `render_page` returns them.

    The first page with a PDF renders alone, in the project itself. A fresh
    TinyTeX updates itself during its first PDF and installs the LaTeX packages
    that page lacks, and two `tlmgr` runs should not change it at once. In 26
    itds previews no later page installed a package (gha#2869); a site where
    later pages do should install those packages beforehand.

    A page that fails in a copy renders again alone, and only that second log is
    printed: the caller's checks read the log, and a problem that came from
    running side by side should not fail the build. The first log goes to the
    job summary, so a site whose pages all fail in a copy shows why.
    """
    alone = next((task for task in tasks if "pdf" in task[1]), None)
    if alone:
        yield alone[0], render_page(project, output_dir, *alone)
    rest = [task for task in tasks if task is not alone]
    if not rest:
        return
    if not os.access(pathlib.Path(project).resolve().parent, os.W_OK):
        # A cluster job's container can hold the project at its read-only root.
        print("The folder that holds the project is read-only, so the pages render one at a time.", flush=True)
        for rel, formats in rest:
            yield rel, render_page(project, output_dir, rel, formats)
        return
    failed = []
    with project_copies(project, output_dir, min(jobs, len(rest))) as copies:
        idle = queue.SimpleQueue()
        for copy in copies:
            idle.put(copy)

        def in_a_copy(task):
            copy = idle.get()
            try:
                return copy, render_page(copy, COPY_OUTPUT, *task, quiet=True)
            finally:
                idle.put(copy)

        pages_of = {copy: [] for copy in copies}
        with ThreadPoolExecutor(len(copies)) as pool:
            for task, (copy, results) in zip(rest, pool.map(in_a_copy, rest)):
                if any(code != 0 for _, _, code, _ in results):
                    failed.append(task)
                    first_failure_summary(task[0], results)
                    continue
                pages_of[copy].append(task[0])
                print("".join(log for *_, log in results), end="", flush=True)
                yield task[0], results
        for copy, pages in pages_of.items():
            collect_from_copy(copy, COPY_OUTPUT, project, output_dir, pages)
    if failed:
        where = " The job summary shows why." if os.environ.get("GITHUB_STEP_SUMMARY") else ""
        print(f"{len(failed)} of {len(tasks)} pages failed beside others and render again alone.{where}", flush=True)
    for rel, formats in failed:
        print(f"{rel} did not build beside other pages; rendering it alone.", flush=True)
        yield rel, render_page(project, output_dir, rel, formats)
