#!/usr/bin/env python3
"""Find genuinely unused imports.

An import is only removable when the name is not used in its own module AND
nobody imports that name *from* this module (a re-export). ``from __future__
import annotations`` is never an unused import.
"""
from __future__ import annotations

import ast
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PKG = ROOT / "famidas"
TESTS = ROOT / "tests"

FUTURE = "__future__"


def module_files() -> list[Path]:
    return [p for p in PKG.rglob("*.py") if "__pycache__" not in p.parts]


def mod_name(path: Path) -> str:
    p = path.relative_to(PKG).with_suffix("")
    parts = list(p.parts)
    if parts[-1] == "__init__":
        parts = parts[:-1]
    return "famidas" + ("." + ".".join(parts) if parts else "")


def main() -> None:
    files = module_files()
    # who imports what from whom
    reexported: dict[str, set[str]] = {}
    for p in files + sorted(TESTS.rglob("*.py")):
        try:
            tree = ast.parse(p.read_text(encoding="utf-8", errors="replace"))
        except SyntaxError:
            continue
        source = mod_name(p) if p.is_relative_to(PKG) else None
        if source is None:
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                for alias in node.names:
                    if alias.name == "*":
                        continue
                    reexported.setdefault(source, set()).add(alias.name)

    results = []
    for p in files:
        text = p.read_text(encoding="utf-8", errors="replace")
        try:
            tree = ast.parse(text)
        except SyntaxError:
            continue
        source = mod_name(p)
        exported = reexported.get(source, set())
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                if node.module == FUTURE:
                    continue
                for alias in node.names:
                    if alias.name == "*":
                        continue
                    bound = alias.asname or alias.name
                    if bound in exported:
                        continue  # re-export: somebody imports it from here
                    if not uses_name(text, bound, node.lineno):
                        results.append({"file": str(p.relative_to(ROOT)).replace("\\", "/"),
                                        "name": bound, "line": node.lineno,
                                        "from": node.module})
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    bound = alias.asname or alias.name.split(".")[0]
                    if not uses_name(text, bound, node.lineno):
                        results.append({"file": str(p.relative_to(ROOT)).replace("\\", "/"),
                                        "name": bound, "line": node.lineno,
                                        "from": alias.name})
    dest = Path(__file__).resolve().parents[2] / ".audit" / "unused_imports.json"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print("removable unused imports:", len(results))
    for r in results:
        print("  %-46s %-20s line %-4d from %s" % (r["file"], r["name"], r["line"], r["from"]))


def uses_name(text: str, name: str, import_line: int) -> bool:
    """True when the name appears on some line other than the import itself."""
    pattern = re.compile(r"\b" + re.escape(name) + r"\b")
    for i, line in enumerate(text.splitlines(), 1):
        if i == import_line:
            continue
        if pattern.search(line):
            return True
    return False


if __name__ == "__main__":
    main()
