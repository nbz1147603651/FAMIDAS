#!/usr/bin/env python3
"""FAMIDAS 结构审计：导入图、孤立模块、循环依赖、死代码候选。

只读分析：不修改任何被审计文件。
输出 JSON 到 stdout。
"""
from __future__ import annotations

import ast
import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
TESTS = ROOT / "tests"
FRONTEND = ROOT / "frontend" / "src"


def rel(p: Path) -> str:
    try:
        return str(p.relative_to(ROOT)).replace("\\", "/")
    except ValueError:
        return str(p)


# ---------------------------------------------------------------- backend graph
def module_name(path: Path) -> str:
    """backend/famidas/x/y.py -> famidas.x.y"""
    try:
        p = path.relative_to(BACKEND).with_suffix("")
    except ValueError:
        p = path.with_suffix("")
    parts = list(p.parts)
    if parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


def collect_py_files() -> list[Path]:
    return sorted(
        p for p in BACKEND.rglob("*.py")
        if "__pycache__" not in p.parts
    )


def parse_imports(path: Path) -> tuple[set[str], set[str]]:
    """returns (intra-backend module deps, third-party top-level deps)"""
    intra: set[str] = set()
    third: set[str] = set()
    try:
        tree = ast.parse(path.read_text(encoding="utf-8", errors="replace"))
    except SyntaxError as e:
        intra.add(f"__SYNTAX_ERROR__:{e.lineno}")
        return intra, third
    pkg = module_name(path)
    pkg_parts = pkg.split(".")
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                top = a.name.split(".")[0]
                if top == "famidas":
                    intra.add(a.name)
                else:
                    third.add(top)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                base = pkg_parts[: len(pkg_parts) - (node.level - 1)] if node.level > 1 else pkg_parts
                mod = ".".join(base + ([node.module] if node.module else []))
                intra.add(mod)
                if node.module:
                    intra.add(f"{mod}.*")
                for a in node.names:
                    intra.add(f"{mod}.{a.name}")
            elif node.module:
                if node.module.split(".")[0] == "famidas":
                    intra.add(node.module)
                    for a in node.names:
                        intra.add(f"{node.module}.{a.name}")
                else:
                    third.add(node.module.split(".")[0])
    return intra, third


def resolve(dep: str, modules: set[str]) -> list[str]:
    """Map a dotted import path to concrete module files."""
    if dep.endswith(".*"):
        base = dep[:-2]
        return [m for m in modules if m == base or m.startswith(base + ".")]
    if dep in modules:
        return [dep]
    # from X import Y -> could be module X.Y or attribute Y of X
    parent, _, leaf = dep.rpartition(".")
    if parent and parent in modules:
        child = f"{parent}.{leaf}"
        if child in modules:
            return [child]
        return [parent]
    return []


def main() -> None:
    py_files = collect_py_files()
    modules = {module_name(p) for p in py_files}
    files_by_mod = {module_name(p): p for p in py_files}

    # test files are consumers too
    test_imports: dict[str, set[str]] = {}
    for p in sorted(TESTS.rglob("*.py")):
        intra, _ = parse_imports(p)
        test_imports[rel(p)] = intra

    graph: dict[str, set[str]] = defaultdict(set)
    third_party: dict[str, set[str]] = {}
    syntax_errors: dict[str, str] = {}
    importers: dict[str, set[str]] = defaultdict(set)

    for p in py_files:
        mod = module_name(p)
        intra, third = parse_imports(p)
        for d in third:
            third_party.setdefault(mod, set()).add(d)
        resolved = set()
        for d in intra:
            if d.startswith("__SYNTAX_ERROR__"):
                syntax_errors[rel(p)] = d
                continue
            resolved.update(resolve(d, modules))
        resolved.discard(mod)
        graph[mod] = resolved
        for r in resolved:
            importers[r].add(mod)

    # tests import targets
    test_targets: set[str] = set()
    for tfile, deps in test_imports.items():
        for d in deps:
            test_targets.update(resolve(d, modules))

    # ---- orphan detection: module not imported by any module, any test, or server
    server_mods = {"famidas.server"}
    orphans = []
    for mod in sorted(modules):
        if mod in server_mods:
            continue
        if importers.get(mod):
            continue
        if mod in test_targets:
            continue
        # check if any test file mentions the module name textually
        mentioned = any(
            mod.split(".")[-1] in t for t in test_imports
        )
        orphans.append({
            "module": mod,
            "file": rel(files_by_mod[mod]),
            "size": files_by_mod[mod].stat().st_size,
            "textual_test_hit": mentioned,
        })

    # ---- cycles (Tarjan SCC)
    index = {}
    low = {}
    onstack = {}
    stack = []
    counter = [0]
    sccs = []

    def strongconnect(v):
        work = [(v, iter(sorted(graph.get(v, ()))))]
        index[v] = low[v] = counter[0]
        counter[0] += 1
        stack.append(v)
        onstack[v] = True
        while work:
            node, it = work[-1]
            advanced = False
            for w in it:
                if w not in index:
                    index[w] = low[w] = counter[0]
                    counter[0] += 1
                    stack.append(w)
                    onstack[w] = True
                    work.append((w, iter(sorted(graph.get(w, ())))))
                    advanced = True
                    break
                elif onstack.get(w):
                    low[node] = min(low[node], index[w])
            if advanced:
                continue
            work.pop()
            if work:
                parent = work[-1][0]
                low[parent] = min(low[parent], low[node])
            if low[node] == index[node]:
                comp = []
                while True:
                    w = stack.pop()
                    onstack[w] = False
                    comp.append(w)
                    if w == node:
                        break
                if len(comp) > 1:
                    sccs.append(sorted(comp))
                elif comp[0] in graph.get(comp[0], ()):
                    sccs.append(sorted(comp))

    for v in sorted(modules):
        if v not in index:
            strongconnect(v)

    # ---- unused public functions (never referenced anywhere in backend/tests)
    all_text = {}
    for p in py_files + sorted(TESTS.rglob("*.py")):
        all_text[rel(p)] = p.read_text(encoding="utf-8", errors="replace")

    def public_defs(path: Path) -> list[str]:
        try:
            tree = ast.parse(path.read_text(encoding="utf-8", errors="replace"))
        except SyntaxError:
            return []
        out = []
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                if not node.name.startswith("_"):
                    out.append(node.name)
        return out

    dead_candidates = []
    for mod, path in files_by_mod.items():
        defs = public_defs(path)
        if not defs:
            continue
        others = {k: v for k, v in all_text.items() if k != rel(path)}
        for d in defs:
            hits = sum(t.count(d) for t in others.values())
            if hits == 0:
                dead_candidates.append({"module": mod, "file": rel(path), "symbol": d})

    # ---- frontend graph
    fe_files = [p for p in FRONTEND.rglob("*") if p.suffix in {".ts", ".tsx"}]
    fe_import: dict[str, set[str]] = {}
    fe_exports: dict[str, list[str]] = {}
    for p in fe_files:
        src = p.read_text(encoding="utf-8", errors="replace")
        try:
            tree = ast.parse(src) if False else None
        except Exception:
            tree = None
        deps = set()
        for line in src.splitlines():
            line = line.strip()
            for prefix in ("import ", "from "):
                if line.startswith(prefix):
                    deps.add(line)
        fe_import[rel(p)] = deps
        # exported symbols
        syms = []
        for line in src.splitlines():
            st = line.strip()
            if st.startswith("export function ") or st.startswith("export const ") or st.startswith("export class ") or st.startswith("export interface ") or st.startswith("export type "):
                parts = st.split()
                if len(parts) >= 3:
                    syms.append(parts[2].split("(")[0].split(":")[0].split("=")[0].strip())
            elif st.startswith("export {"):
                syms.append(st)
        fe_exports[rel(p)] = syms

    fe_text = {rel(p): p.read_text(encoding="utf-8", errors="replace") for p in fe_files}
    fe_unused = []
    for f, syms in fe_exports.items():
        others = {k: v for k, v in fe_text.items() if k != f}
        for s in syms:
            if len(s) > 60:
                continue
            hits = sum(t.count(s) for t in others.values())
            if hits == 0:
                fe_unused.append({"file": f, "symbol": s})

    result = {
        "backend": {
            "module_count": len(modules),
            "loc": sum(len(all_text[rel(p)].splitlines()) for p in py_files),
            "third_party": sorted({d for s in third_party.values() for d in s}),
            "per_module_third_party": {k: sorted(v) for k, v in sorted(third_party.items())},
            "orphans": orphans,
            "cycles": sccs,
            "syntax_errors": syntax_errors,
            "dead_candidates": dead_candidates,
            "modules_without_init": sorted(
                rel(p.parent) for p in py_files
                if p.name != "__init__.py" and not (p.parent / "__init__.py").exists()
            ),
            "graph": {k: sorted(v) for k, v in sorted(graph.items())},
            "importers": {k: sorted(v) for k, v in sorted(importers.items())},
        },
        "frontend": {
            "file_count": len(fe_files),
            "unused_exports": fe_unused,
            "exports": fe_exports,
        },
    }
    out = Path(__file__).with_name("structure.json")
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"written: {out}")


if __name__ == "__main__":
    main()
