#!/usr/bin/env python3
"""Write the selftest's fixture repositories for check-derivations.

Usage: python3 check-derivations/tests/make_fixture.py OUT
writes OUT/good (a correct proof) and OUT/bad (the same proof with a step whose
justification names a rule the step does not use), each a subfile and its sidecar
under chapters/_subfiles/, from the self-test's copy of a real proof.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_check_derivations import PROOF, SIDECAR, mutate  # noqa: E402

BROKEN = mutate(r"\text{linearity of expectation}", r"\text{reorder}")


def write(root: Path, proof: str) -> None:
    sub = root / "chapters" / "_subfiles"
    sub.mkdir(parents=True, exist_ok=True)
    (sub / "_thm-x.qmd").write_text(proof, encoding="utf-8")
    (sub / "_thm-x.derivations.yml").write_text(SIDECAR, encoding="utf-8")


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    out = Path(sys.argv[1])
    write(out / "good", PROOF)
    write(out / "bad", BROKEN)
    return 0


if __name__ == "__main__":
    sys.exit(main())
