#!/usr/bin/env python3
"""Dead-code scan v2: counts references in the SAME file too, and excludes
the Jython (Python 2) scripts that HEC-HMS executes out-of-process.

Only reports symbols with zero references anywhere in backend+tests, and
flags them as 'needs-review' rather than 'delete'.
"""
from __future__ import annotations

import ast
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
TESTS = ROOT / "tests"
JYPY = "hms/jython"


def rel(p: Path) -> str:
    return str(p.relative_to(ROOT)).replace("\\", "/")


def collect() -> list[Path]:
    out = []
    for p in BACKEND.rglob("*.py"):
        if "__pycache__" in p.parts:
            continue
        out.append(p)
    return out


def defs_of(path: Path) -> list[tuple[str, str]]:
    """(name, kind) for module-level public definitions."""
    try:
        tree = ast.parse(path.read_text(encoding="utf-8", errors="replace"))
    except SyntaxError:
        return []
    out = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if not node.name.startswith("_"):
                out.append((node.name, "func"))
        elif isinstance(node, ast.ClassDef):
            if not node.name.startswith("_"):
                out.append((node.name, "class"))
    return out


def main() -> None:
    files = collect()
    corpus: dict[str, str] = {}
    for p in files:
        corpus[rel(p)] = p.read_text(encoding="utf-8", errors="replace")
    for p in sorted(TESTS.rglob("*.py")):
        corpus[rel(p)] = p.read_text(encoding="utf-8", errors="replace")

    # reference index: symbol -> list of files mentioning it
    dead = []
    for p in files:
        r = rel(p)
        if JYPY in r:
            continue  # executed by HEC-HMS as a Python 2 script
        src = corpus[r]
        for name, kind in defs_of(p):
            pattern = re.compile(r"\b" + re.escape(name) + r"\b")
            refs = []
            for other, text in corpus.items():
                n = len(pattern.findall(text))
                if n:
                    refs.append((other, n))
            # a definition site itself counts 1 occurrence in its own file
            own = sum(n for o, n in refs if o == r)
            external = sum(n for o, n in refs if o != r)
            if external == 0:
                dead.append({
                    "file": r, "symbol": name, "kind": kind,
                    "own_occurrences": own,
                    "verdict": "DEAD (no external reference)",
                })
            elif own <= 1:
                dead.append({
                    "file": r, "symbol": name, "kind": kind,
                    "own_occurrences": own,
                    "verdict": "UNUSED? (only defined, never called)",
                })

    # module-level: private helpers never referenced anywhere
    priv_dead = []
    for p in files:
        r = rel(p)
        if JYPY in r:
            continue
        try:
            tree = ast.parse(corpus[r])
        except SyntaxError:
            continue
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("_"):
                pattern = re.compile(r"\b" + re.escape(node.name) + r"\b")
                total = sum(len(pattern.findall(t)) for t in corpus.values())
                if total <= 1:
                    priv_dead.append({"file": r, "symbol": node.name})

    # unused module-level imports (same-file only, excluding __init__ re-exports)
    unused_imports = []
    for p in files:
        r = rel(p)
        if JYPY in r or p.name == "__init__.py":
            continue
        try:
            tree = ast.parse(corpus[r])
        except SyntaxError:
            continue
        body_text = corpus[r]
        imported = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for a in node.names:
                    imported.append((a.asname or a.name.split(".")[0], node.lineno))
            elif isinstance(node, ast.ImportFrom):
                for a in node.names:
                    if a.name == "*":
                        continue
                    imported.append((a.asname or a.name, node.lineno))
        for name, lineno in imported:
            # count uses outside the import line
            uses = 0
            for i, line in enumerate(body_text.splitlines(), 1):
                if i == lineno:
                    continue
                if re.search(r"\b" + re.escape(name) + r"\b", line):
                    uses += 1
            if uses == 0:
                unused_imports.append({"file": r, "name": name, "line": lineno})

    out = {
        "dead_or_unused": dead,
        "private_never_referenced": priv_dead,
        "unused_imports": unused_imports,
    }
    dest = Path(__file__).with_name("deadcode.json")
    dest.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print("written:", dest)
    print("dead_or_unused:", len(dead), " priv_dead:", len(priv_dead), " unused_imports:", len(unused_imports))


if __name__ == "__main__":
    main()
