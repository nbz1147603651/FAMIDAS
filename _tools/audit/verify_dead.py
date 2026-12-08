#!/usr/bin/env python3
"""Classify the never-called symbols.

A symbol is only a deletion candidate when *nothing* in the repository refers
to it. The scan looks at the package, the tests, the documentation and the
tools, because a formula can be named in a spec document without being called
from Python.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".pytest_cache", "midas-help",
             "midas-api", "output", "hydro_workspace", "方案设计师2026帮助_raw",
             "架构分析", "帮助文本", "MIDAS知识总纲"}
# The audit's own output would otherwise count as a reference to every symbol.
SKIP_FILES = {"_tools/audit/deadcode.json", "_tools/audit/structure.json",
              "_tools/audit/frontend_graph.json", "_tools/audit/dead_verified.json"}


def corpus() -> dict[str, str]:
    out: dict[str, str] = {}
    for dirpath, dirnames, filenames in os.walk(ROOT):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for name in filenames:
            if not name.lower().endswith((".py", ".md", ".txt", ".json", ".tsx", ".ts",
                                           ".toml", ".j2", ".tpl")):
                continue
            path = Path(dirpath) / name
            rel = str(path.relative_to(ROOT)).replace("\\", "/")
            if rel in SKIP_FILES:
                continue
            try:
                out[rel] = path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
    return out


def main() -> None:
    dead = json.loads((Path(__file__).with_name("deadcode.json")).read_text(encoding="utf-8"))
    truly = [d for d in dead["dead_or_unused"]
             if d["verdict"].startswith("DEAD") and d["own_occurrences"] <= 1]
    texts = corpus()
    report = []
    for item in truly:
        pattern = re.compile(r"\b" + re.escape(item["symbol"]) + r"\b")
        # The scan was run before the package moved; normalise the old prefix.
        defining = item["file"].replace("backend/famidas/", "famidas/")
        hits = []
        for rel, text in texts.items():
            n = len(pattern.findall(text))
            if n:
                hits.append((rel, n))
        external = [(r, n) for r, n in hits if r != defining]
        report.append({
            "file": item["file"],
            "symbol": item["symbol"],
            "own": item["own_occurrences"],
            "external_refs": external,
            "verdict": "REFERENCED ELSEWHERE" if external else "UNREFERENCED EVERYWHERE",
        })
    dest = Path(__file__).with_name("dead_verified.json")
    dest.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    for r in report:
        flag = "KEEP  " if r["external_refs"] else "DELETE"
        print("%-7s %-42s %-32s %s" % (flag, r["file"].split("/")[-1], r["symbol"],
                                      ", ".join(f"{p}" for p, _ in r["external_refs"])[:60]))


if __name__ == "__main__":
    main()
