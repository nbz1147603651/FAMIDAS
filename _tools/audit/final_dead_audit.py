#!/usr/bin/env python3
"""Final dead-symbol audit, single pass.

Every candidate name is matched with one combined pattern, so the corpus is
walked once instead of once per symbol.
"""
from __future__ import annotations

import ast
import os
import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PKG = ROOT / "famidas"
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".pytest_cache", "midas-help",
             "midas-api", "output", "hydro_workspace", "方案设计师2026帮助_raw",
             "架构分析", "帮助文本", "MIDAS知识总纲"}
TEXT_EXT = (".py", ".md", ".txt", ".json", ".tsx", ".ts", ".toml", ".j2", ".tpl")

# The audit's own reports would count as references.
SKIP_PREFIX = "_tools/audit/"


def main() -> None:
    # ---- 1. collect the candidates
    candidates: list[tuple[str, str, int]] = []
    for path in sorted(PKG.rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        rel = str(path.relative_to(ROOT)).replace("\\", "/")
        try:
            tree = ast.parse(path.read_text(encoding="utf-8", errors="replace"))
        except SyntaxError:
            continue
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) \
                    and not node.name.startswith("_"):
                candidates.append((rel, node.name, node.lineno))
    names = {name for _, name, _ in candidates}
    pattern = re.compile(r"\b(" + "|".join(sorted(map(re.escape, names), key=len, reverse=True)) + r")\b")

    # ---- 2. one pass over the corpus, counting per file
    per_file: dict[str, Counter] = {}
    for dirpath, dirnames, filenames in os.walk(ROOT):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for filename in filenames:
            if not filename.lower().endswith(TEXT_EXT):
                continue
            path = Path(dirpath) / filename
            rel = str(path.relative_to(ROOT)).replace("\\", "/")
            if rel.startswith(SKIP_PREFIX):
                continue
            try:
                text = path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            counts = Counter(pattern.findall(text))
            if counts:
                per_file[rel] = counts

    # ---- 3. classify
    dead, alive = [], []
    for rel, name, lineno in candidates:
        total = sum(c.get(name, 0) for c in per_file.values())
        own = per_file.get(rel, Counter()).get(name, 0)
        external = total - own
        if total == 0:
            dead.append((rel, name, lineno, 0))
        elif external == 0 and own <= 1:
            # only the definition itself: defined and never called
            dead.append((rel, name, lineno, own))
        else:
            alive.append((rel, name, lineno))

    print("candidates: %d   referenced: %d   unreferenced: %d\n" % (
        len(candidates), len(alive), len(dead)))
    print("=== unreferenced (defined, never called anywhere) ===")
    for rel, name, lineno, own in sorted(dead):
        print("  %-46s %-32s L%d (own=%d)" % (rel, name, lineno, own))


if __name__ == "__main__":
    main()
