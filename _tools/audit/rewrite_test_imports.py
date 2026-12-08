#!/usr/bin/env python3
"""Rewrite the test imports onto the single package root.

Before the restructure the tests used two import roots (``famidas.*`` and
``backend.famidas.*``) for the same files, so a module could be loaded twice
under two names. Now the package sits at the repository root and every import
is ``famidas.*``.
"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TESTS = ROOT / "tests"

# `from backend.famidas.x import y`  ->  `from famidas.x import y`
BACKEND_PREFIX = re.compile(r"\bbackend\.famidas\b")
# The sys.path juggling is no longer needed: pyproject sets `pythonpath = ["."]`.
PATH_HACK = re.compile(
    r"^sys\.path\.insert\(0,\s*str\(ROOT\s*/\s*[\"']backend[\"']\)\)\s*\n",
    re.MULTILINE,
)
ROOT_DECL = re.compile(r"^ROOT\s*=\s*Path\(__file__\)\.resolve\(\)\.parents\[1\]\s*\n", re.MULTILINE)


def main() -> None:
    changed = []
    for path in sorted(TESTS.glob("*.py")):
        original = path.read_text(encoding="utf-8")
        text = BACKEND_PREFIX.sub("famidas", original)
        text = PATH_HACK.sub("", text)
        # A ROOT constant is still needed where it is used for examples/paths.
        if "ROOT" not in re.sub(ROOT_DECL, "", text) and ROOT_DECL.search(text):
            text = ROOT_DECL.sub("", text)
        if text != original:
            path.write_text(text, encoding="utf-8")
            changed.append(path.name)
    print("rewritten:", ", ".join(changed) if changed else "(none)")


if __name__ == "__main__":
    main()
