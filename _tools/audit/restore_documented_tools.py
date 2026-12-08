"""Restore the scripts and evidence that the documentation refers to.

The scratch sweep removed every `_`-prefixed file, but some of them are part
of a documented procedure: the BDN indexer document lists the `_arc_*` probes
as its verification steps, and the feasibility document cites the raw logs as
the evidence behind its conclusions. Those are restored; the remaining
one-off probes stay deleted.
"""
from __future__ import annotations

import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

# Referenced as verification steps by docs/方案设计师-BDN清单索引器.md
KEEP_SCRIPTS = [
    "_arc_dump.py", "_arc_explore.py", "_arc_headvar.py", "_arc_ids.py",
    "_arc_link.py", "_arc_objects.py", "_arc_rows.py",
    "_verify_claims.py",
]

# Referenced as evidence by docs/方案设计师-BDN直接解析可行性判定.md
KEEP_EVIDENCE = [
    "_bdn_inventory.log", "_bdn_v4_probe.log",
    "_install_v4_logic_scan.log", "_verify_claims.log",
    "_updateDBModel_exporters.txt",
]

# Referenced by MIDAS帮助文档-总览.md
KEEP_TOTAL = ["_verify_loss.py", "_verify_midas.py"]


def restore(names: list[str]) -> None:
    for name in names:
        rel = f"_tools/{name}"
        target = ROOT / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        result = subprocess.run(
            ["git", "show", f"HEAD:{rel}"], cwd=str(ROOT), capture_output=True)
        if result.returncode != 0:
            print("  not in HEAD:", rel)
            continue
        target.write_bytes(result.stdout)
        print("  restored:", rel)


if __name__ == "__main__":
    print("restoring documented scripts")
    restore(KEEP_SCRIPTS)
    print("restoring cited evidence")
    restore(KEEP_EVIDENCE)
    print("restoring scripts named in the overview")
    restore(KEEP_TOTAL)
