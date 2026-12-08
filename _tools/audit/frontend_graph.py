#!/usr/bin/env python3
"""Frontend module graph: which files import which, and which exports are
genuinely unreferenced (counting same-file usage).

Type-only usage matters here: `import type {Row}` is a real reference.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "frontend" / "src"

IMPORT_RE = re.compile(
    r"""import\s+(?:type\s+)?(?:(?P<names>[^'"]*?)\s+from\s+)?['"](?P<mod>[^'"]+)['"]""",
    re.MULTILINE,
)
EXPORT_RE = re.compile(
    r"^export\s+(?:declare\s+)?(?:async\s+)?"
    r"(?:function|const|class|interface|type|enum|let|var)\s+(?P<name>[A-Za-z_$][\w$]*)",
    re.MULTILINE,
)
EXPORT_LIST_RE = re.compile(r"^export\s*\{([^}]*)\}", re.MULTILINE)


def main() -> None:
    files = sorted(p for p in SRC.rglob("*") if p.suffix in {".ts", ".tsx"})
    rel = lambda p: str(p.relative_to(ROOT)).replace("\\", "/")
    text = {rel(p): p.read_text(encoding="utf-8", errors="replace") for p in files}

    # --- import edges
    edges: dict[str, set[str]] = {f: set() for f in text}
    imported_symbols: dict[str, set[str]] = {f: set() for f in text}
    for f, src in text.items():
        for m in IMPORT_RE.finditer(src):
            mod = m.group("mod")
            names = m.group("names") or ""
            if mod.startswith("."):
                base = (SRC / f).parent
                target = (base / mod).resolve()
                try:
                    relt = rel(target.relative_to(ROOT))
                except ValueError:
                    relt = mod
                edges[f].add(relt)
            else:
                edges[f].add(f"external:{mod}")
            # collect the named bindings
            names = names.replace("{", " ").replace("}", " ")
            for part in names.split(","):
                part = part.strip().replace("type ", "")
                if not part:
                    continue
                part = part.split(" as ")[-1].strip()
                if part and part != "*":
                    imported_symbols[f].add(part)

    # --- exported symbols per file
    exports: dict[str, set[str]] = {}
    for f, src in text.items():
        names = set(EXPORT_RE.findall(src))
        for group in EXPORT_LIST_RE.findall(src):
            for part in group.split(","):
                part = part.strip().split(" as ")[-1].strip()
                if part:
                    names.add(part)
        exports[f] = names

    # --- unused exports: not imported anywhere (including own file) and not
    #     used as a local identifier in its own file beyond the definition.
    unused = []
    for f, names in exports.items():
        for name in sorted(names):
            referenced = False
            for other, src in text.items():
                if other == f:
                    # count uses in own file excluding the export/decl line
                    body = "\n".join(
                        ln for i, ln in enumerate(src.splitlines(), 1)
                        if not re.match(r"^\s*export\s+(?:declare\s+)?(?:async\s+)?"
                                        r"(?:function|const|class|interface|type|enum)\s+" + re.escape(name) + r"\b",
                                        ln)
                    )
                    if re.search(r"\b" + re.escape(name) + r"\b", body):
                        referenced = True
                        break
                else:
                    if name in imported_symbols.get(other, ()):
                        referenced = True
                        break
                    if re.search(r"\b" + re.escape(name) + r"\b", src):
                        referenced = True
                        break
            if not referenced:
                unused.append({"file": f, "symbol": name})

    # --- files never imported by any other file (orphan modules)
    imported_files: set[str] = set()
    for f, targets in edges.items():
        for t in targets:
            if not t.startswith("external:"):
                imported_files.add(t)

    orphans = []
    for f in text:
        if f.endswith("main.tsx"):
            continue
        if f not in imported_files:
            orphans.append(f)

    # --- entry points
    entry = json.loads((ROOT / "frontend" / "package.json").read_text(encoding="utf-8"))
    out = {
        "files": {f: {"imports": sorted(t for t in edges[f]), "exports": sorted(exports[f])} for f in text},
        "unused_exports": unused,
        "orphan_files": orphans,
        "external_deps": sorted({t.split(":", 1)[1] for ts in edges.values() for t in ts if t.startswith("external:")}),
        "entry": entry.get("scripts", {}),
    }
    dest = Path(__file__).resolve().parents[2] / ".audit" / "frontend_graph.json"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print("written:", dest)
    print("unused_exports:", len(unused), "orphan_files:", len(orphans))


if __name__ == "__main__":
    main()
