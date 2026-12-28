"""Import every content-check script on the running Python.

A caller's cluster runs the checks with its own Python, 3.9 on the CSE cluster,
so a script that uses newer syntax, or a newer regular expression, works in
gha's own CI and crashes there (Morrison-Lab/lds#4360). A script compiles its
patterns when it is imported, so importing it is enough to find both.

Run it with the oldest Python that callers use:

    python3.9 .github/workflows/scripts/import_check_scripts.py
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "check-common"))
import diffscope  # noqa: E402


def check_scripts() -> list[Path]:
    """Each check script, one or more in a `check-*` directory."""
    return sorted(ROOT.glob("check-*/check*.py"))


def import_error(path: Path) -> str:
    """What importing `path` raises, or "" when it imports."""
    name = path.stem.replace("-", "_")
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    sys.path.insert(0, str(path.parent))
    try:
        spec.loader.exec_module(module)
    except ModuleNotFoundError as error:
        # A package that a check installs for itself is not a version problem.
        if (path.parent / "requirements.txt").exists():
            print(f"skip {path.relative_to(ROOT)}: needs {error.name}")
            return ""
        return repr(error)
    except (Exception, SystemExit) as error:
        return repr(error)
    finally:
        sys.path.pop(0)
        del sys.modules[name]
    return ""


def main() -> int:
    paths = check_scripts()
    version = ".".join(str(part) for part in sys.version_info[:2])
    failed = 0
    for path in paths:
        error = import_error(path)
        if error:
            failed += 1
            print(f"::error file={diffscope.escape_property(path.relative_to(ROOT))}"
                  f"::does not import on Python {version}: {error}")
    print(f"{len(paths)} check script(s) read, {failed} do not import on "
          f"Python {version}")
    return 1 if failed or not paths else 0


if __name__ == "__main__":
    sys.exit(main())
