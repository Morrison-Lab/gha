"""scripts/hold-knitr.R replaces a knitr that stops on a silent chunk (gha#2733).

The cases install small stand-in packages named knitr, whose `engine_output()`
works, fails, or warns, so they need R but no network.
"""

import os
import pathlib
import shutil
import subprocess

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "hold-knitr.R"

# CI sets REQUIRE_RSCRIPT, so a runner that lost R fails instead of skipping.
if shutil.which("Rscript") is None and os.environ.get("REQUIRE_RSCRIPT") == "1":
    raise RuntimeError("REQUIRE_RSCRIPT=1 but Rscript is not on PATH")
pytestmark = pytest.mark.skipif(shutil.which("Rscript") is None, reason="needs Rscript")

WORKS = "NULL"
FAILS = 'stop("attempt to set an attribute on NULL")'
WARNS = 'warning("structure(NULL, *) is deprecated")'


def source(tmp_path, version, body):
    """The source directory of a stand-in knitr."""
    pkg = tmp_path / f"src-{version}" / "knitr"
    (pkg / "R").mkdir(parents=True)
    (pkg / "DESCRIPTION").write_text(
        f"Package: knitr\nVersion: {version}\nTitle: Stand-in\nDescription: Stand-in.\n"
        "License: GPL\nAuthor: Nobody\nMaintainer: Nobody <nobody@example.invalid>\n"  # phi-allow
    )
    (pkg / "NAMESPACE").write_text("export(engine_output)\nexport(opts_chunk)\n")
    (pkg / "R" / "knitr.R").write_text(
        "opts_chunk <- list(merge = function(x) x)\n"
        f"engine_output <- function(options, code, out) {{ stopifnot(is.list(out)); {body} }}\n"
    )
    return pkg


def environment(lib, **extra):
    """R's own library and `lib` only, so a knitr elsewhere on the machine is not seen."""
    empty = lib.parent / "no-library"
    empty.mkdir(exist_ok=True)
    env = {k: v for k, v in os.environ.items() if k not in ("R_LIBS", "R_LIBS_USER")}
    return {**env, "R_LIBS": str(lib), "R_LIBS_USER": str(empty), "R_LIBS_SITE": str(empty), **extra}


def hold(tmp_path, installed, body, held="1.52", args=()):
    """Install knitr `installed` and run the script; (result, version afterwards)."""
    lib = tmp_path / "lib"
    lib.mkdir()
    env = environment(lib)
    if installed:
        subprocess.run(["R", "CMD", "INSTALL", "--no-docs", f"--library={lib}",
                        str(source(tmp_path, installed, body))],
                       env=env, check=True, capture_output=True)
    replacement = tmp_path / "missing"
    if held:
        replacement = source(tmp_path / "held", held, WORKS)
    env["HOLD_KNITR_SOURCE"] = str(replacement)
    result = subprocess.run(["Rscript", str(SCRIPT), *args], env=env,
                            capture_output=True, text=True, check=False)
    found = subprocess.run(
        ["Rscript", "-e", 'cat(if (nzchar(system.file(package = "knitr")))'
         ' as.character(packageVersion("knitr")))'],
        env=env, capture_output=True, text=True, check=True).stdout
    return result, found


@pytest.mark.parametrize("body", [FAILS, WARNS])
def test_a_knitr_that_fails_is_replaced(tmp_path, body):
    result, version = hold(tmp_path, "1.53", body)
    assert result.returncode == 0, result.stderr
    assert version == "1.52"
    assert "::warning::" not in result.stderr


def test_a_fixed_knitr_is_kept(tmp_path):
    result, version = hold(tmp_path, "1.54", WORKS)
    assert result.returncode == 0, result.stderr
    assert version == "1.54"
    assert "Installing" not in result.stderr


def test_an_older_knitr_is_never_raised(tmp_path):
    result, version = hold(tmp_path, "1.45", FAILS)
    assert result.returncode == 0, result.stderr
    assert version == "1.45"


def test_no_knitr_is_no_error(tmp_path):
    result, version = hold(tmp_path, None, None)
    assert result.returncode == 0, result.stderr
    assert version == ""


def test_a_failed_download_warns_and_goes_on(tmp_path):
    # The render may hold no silent chunk, so the job is not stopped here.
    result, version = hold(tmp_path, "1.53", FAILS, held=None)
    assert result.returncode == 0, result.stderr
    assert version == "1.53"
    assert "::warning::could not install knitr 1.52" in result.stderr


def test_the_replacement_goes_into_the_named_library(tmp_path):
    job_lib = tmp_path / "job-lib"
    job_lib.mkdir()
    result, version = hold(tmp_path, "1.53", FAILS, args=[str(job_lib)])
    assert result.returncode == 0, result.stderr
    assert (job_lib / "knitr" / "DESCRIPTION").is_file()
    # The image's own copy is left alone.
    assert version == "1.53"


def test_the_probe_gets_its_library_in_a_way_that_works_on_windows() -> None:
    """R on Windows pastes system2()'s `env` after the command, as an argument."""
    code = [line for line in SCRIPT.read_text(encoding="utf-8").splitlines()
            if not line.lstrip().startswith("#")]
    assert not any("env =" in line for line in code)
    assert any("Sys.setenv(R_LIBS" in line for line in code)
