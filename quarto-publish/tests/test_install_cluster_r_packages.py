"""install-cluster-r-packages.R reads the caller's `r-packages` input (gha#2007).

The input is documented as space-, comma- or newline-separated, and the
runner-side install splits it on `[[:space:],]+`, so the cluster-side script
must split it the same way. These cases run the real script on packages every
R installation carries, so nothing is installed and no network is needed.
"""

import os
import pathlib
import shutil
import subprocess

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "quarto-publish" / "install-cluster-r-packages.R"

# CI sets REQUIRE_RSCRIPT, so a runner that lost R fails instead of skipping.
if shutil.which("Rscript") is None and os.environ.get("REQUIRE_RSCRIPT") == "1":
    raise RuntimeError("REQUIRE_RSCRIPT=1 but Rscript is not on PATH")
pytestmark = pytest.mark.skipif(shutil.which("Rscript") is None, reason="needs Rscript")


def run(tmp_path, specs, env=None):
    spec_file = tmp_path / "r-packages.txt"
    spec_file.write_text(specs)
    return subprocess.run(
        ["Rscript", str(SCRIPT), str(tmp_path / "lib"), str(spec_file)],
        capture_output=True, text=True, check=False,
        env={**os.environ, **(env or {})},
    )


@pytest.mark.parametrize("specs", [
    "any::stats, any::utils\n",
    "any::stats any::utils\n",
    "any::stats\ncran::utils\ntools\n",
    "any::stats,\n  utils ,tools\n# a comment, ignored\n",
])
def test_every_documented_separator_is_split(tmp_path, specs):
    result = run(tmp_path, specs)
    assert result.returncode == 0, result.stderr
    assert "::warning::" not in result.stdout + result.stderr


@pytest.mark.parametrize("spec", ["owner/stats", "github::owner/stats@v1", "owner/stats@feature/x"])
def test_a_present_github_package_is_not_installed(tmp_path, spec):
    # The package name comes from the repository, with the ref stripped
    # first, since a ref may hold a slash.
    result = run(tmp_path, spec + "\n")
    assert result.returncode == 0, result.stderr
    assert "from GitHub" not in result.stderr
    assert "Installing" not in result.stdout + result.stderr


@pytest.mark.parametrize("prefix", ["", "any::", "cran::"])
def test_a_present_version_is_not_installed(tmp_path, prefix):
    version = subprocess.run(
        ["Rscript", "-e", "cat(as.character(packageVersion('stats')))"],
        capture_output=True, text=True, check=True,
    ).stdout
    result = run(tmp_path, f"{prefix}stats@{version}\n")
    assert result.returncode == 0, result.stderr
    assert "Installing" not in result.stdout + result.stderr
    assert "::warning::" not in result.stdout + result.stderr


# Reaches CRAN, for remotes and for the older version of a small package.
# `any::mime` loads the newer mime first, so a check that read the loaded copy
# would call the install a failure.
@pytest.mark.parametrize("specs", ["mime@0.12\n", "any::mime mime@0.12\n"])
def test_another_version_is_installed(tmp_path, specs):
    result = run(tmp_path, specs)
    assert result.returncode == 0, result.stderr
    description = tmp_path / "lib" / "mime" / "DESCRIPTION"
    assert "Version: 0.12\n" in description.read_text()


def test_an_unsupported_form_is_reported_and_skipped(tmp_path):
    result = run(tmp_path, "bioc::Biobase, any::stats\n")
    assert result.returncode == 0, result.stderr
    assert "'bioc::Biobase'" in result.stderr
    assert "any::stats" not in result.stderr


@pytest.mark.parametrize("specs", ["", "\n", "# only a comment\n"])
def test_an_empty_spec_file_installs_nothing(tmp_path, specs):
    result = run(tmp_path, specs)
    assert result.returncode == 0, result.stderr
    assert "Installing" not in result.stdout + result.stderr


def write_description(tmp_path, imports):
    pkg = tmp_path / "pkg"
    pkg.mkdir()
    (pkg / "DESCRIPTION").write_text(
        f"Package: pkg\nVersion: 0.1\nDepends: R (>= 4.0)\nImports: {imports}\n"
    )
    return pkg


def test_deps_of_a_description_with_present_imports_pass(tmp_path):
    pkg = write_description(tmp_path, "stats, utils")
    result = run(tmp_path, f"deps::{pkg}\n")
    assert result.returncode == 0, result.stderr


# The two cases below reach CRAN (for remotes and for the missing package).
def test_deps_that_cannot_be_installed_fail(tmp_path):
    # install_deps only warns when a dependency fails to install.
    pkg = write_description(tmp_path, "stats, gha2011nosuchpkg")
    result = run(tmp_path, f"deps::{pkg}\n")
    assert result.returncode != 0
    assert "could not install gha2011nosuchpkg" in result.stderr


def test_a_cran_package_that_cannot_be_installed_fails(tmp_path):
    result = run(tmp_path, "any::gha2011nosuchpkg\n")
    assert result.returncode != 0
    assert "could not install gha2011nosuchpkg" in result.stderr


# Reaches Posit's mirror. The first repository lists the package but lacks its
# file, as CRAN's did when a render failed on `desc` (araomm, 2026-12-29).
def test_a_failed_download_is_tried_again(tmp_path):
    contrib = tmp_path / "repo" / "src" / "contrib"
    contrib.mkdir(parents=True)
    (contrib / "PACKAGES").write_text("Package: praise\nVersion: 1.0.0\n")
    profile = tmp_path / "Rprofile"
    profile.write_text(f'options(repos = c(CRAN = "file://{tmp_path}/repo"))\n')
    empty = tmp_path / "empty"
    empty.mkdir()
    result = run(tmp_path, "any::praise\n", {
        "R_PROFILE_USER": str(profile), "R_LIBS": str(empty),
        "R_LIBS_USER": str(empty), "R_LIBS_SITE": str(empty),
    })
    assert result.returncode == 0, result.stderr
    assert "Trying again: praise" in result.stderr
    assert (tmp_path / "lib" / "praise" / "DESCRIPTION").exists()


def test_a_version_that_cannot_be_installed_fails(tmp_path):
    result = run(tmp_path, "gha2011nosuchpkg@1.0\n")
    assert result.returncode != 0
    assert "couldn't find package 'gha2011nosuchpkg'" in result.stderr
