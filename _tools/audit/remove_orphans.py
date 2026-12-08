#!/usr/bin/env python3
"""Remove the orphaned application-level helpers.

Only symbols that are unreferenced anywhere in the repository are removed, and
the standards library (`famidas/codes`) is left untouched: it is the clause
surface the workbench is required to implement, not leftover code.
"""
from __future__ import annotations

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

# file -> symbols to delete
TARGETS: dict[str, list[str]] = {
    "famidas/solver/bridge_run.py": ["self_weight_case", "uniform_beam_load"],
    "famidas/hydro/processes.py": ["live_count"],
    "famidas/hydro/numerics.py": ["incremental_from_cumulative", "time_of_peak_min"],
    "famidas/hydro/layout.py": ["upstream_of"],
    "famidas/hydro/contracts.py": ["normalise_scenarios", "checks_from_dicts"],
    "famidas/hydro/hms/dss.py": ["block_date", "distinct_values"],
    "famidas/ingest/materials.py": ["resolve_all"],
    "famidas/hydro/hms/jython/_common.py": ["iso_to_hec_minutes", "open_dss"],
}


def remove(path: Path, names: list[str]) -> None:
    source = path.read_text(encoding="utf-8")
    lines = source.splitlines(keepends=True)
    tree = ast.parse(source)
    spans: list[tuple[int, int]] = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) \
                and node.name in names:
            start = node.lineno - 1
            end = node.end_lineno
            # swallow the blank lines that separated the definition
            while end < len(lines) and lines[end].strip() == "":
                end += 1
            spans.append((start, end))
    if not spans:
        raise SystemExit(f"nothing removed from {path}")
    for start, end in sorted(spans, reverse=True):
        del lines[start:end]
    path.write_text("".join(lines), encoding="utf-8")
    print(f"{path.relative_to(ROOT)}: removed {len(spans)}")


def main() -> None:
    for rel, names in TARGETS.items():
        remove(ROOT / rel, names)


if __name__ == "__main__":
    main()
