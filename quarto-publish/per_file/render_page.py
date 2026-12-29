"""Render one page in each of its formats, each in its own Quarto process."""
import subprocess
import time

from per_file.joined_llms_txt import joined_llms_txt
from per_file.kept_frozen_page import kept_frozen_page


def render_page(project, output_dir, rel, formats, quiet=False):
    """Render the page REL; return [(format, seconds, exit code, log)].

    The log prints as it comes and is returned empty. With QUIET it is returned
    and not printed, so that pages rendered side by side do not mix their lines.
    """
    results = []
    for fmt in formats:
        header = f"::group::quarto render {rel} --to {fmt}\n"
        if not quiet:
            print(header, end="", flush=True)
        started = time.monotonic()
        with kept_frozen_page(project, rel, fmt), joined_llms_txt(project, output_dir, fmt):
            done = subprocess.run(
                ["quarto", "render", rel, "--to", fmt, "--output-dir", output_dir],
                cwd=project, check=False, text=True, errors="replace",
                stdout=subprocess.PIPE if quiet else None,
                stderr=subprocess.STDOUT if quiet else None,
            )
        seconds = time.monotonic() - started
        footer = f"Rendered {rel} --to {fmt} in {seconds:.0f} s\n::endgroup::\n"
        if not quiet:
            print(footer, end="", flush=True)
        results.append((fmt, seconds, done.returncode, header + done.stdout + footer if quiet else ""))
    return results
