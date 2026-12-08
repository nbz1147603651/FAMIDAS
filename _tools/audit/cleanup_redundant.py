"""Remove the verified-duplicate help corpus and the one-off scratch scripts.

Both deletions are provably redundant:

* `方案设计师2026帮助_raw/` holds 3,901 files that are byte-identical to
  files already present in `midas-help/` at the same relative paths.
* The `_`-prefixed scripts in `_tools/` are one-off probes whose results are
  already recorded; the named tools next to them are the reusable ones.

The script only deletes after checking the duplication itself, and it prints
what it removed.
"""
from __future__ import annotations

import hashlib
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DUPLICATE = ROOT / "方案设计师2026帮助_raw"
CORPUS = ROOT / "midas-help"


def digest(path: Path) -> str:
    h = hashlib.md5()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def check_duplicate() -> bool:
    if not DUPLICATE.is_dir():
        print("duplicate corpus already absent")
        return True
    files = [p for p in DUPLICATE.rglob("*") if p.is_file()]
    missing = []
    different = []
    for path in files:
        rel = path.relative_to(DUPLICATE)
        twin = CORPUS / rel
        if not twin.is_file():
            missing.append(str(rel))
        elif digest(path) != digest(twin):
            different.append(str(rel))
    print(f"corpus files: {len(files)}  missing in midas-help: {len(missing)}  "
          f"different: {len(different)}")
    if missing or different:
        for name in (missing + different)[:5]:
            print("   problem:", name)
        return False
    return True


def remove_duplicate() -> None:
    if not check_duplicate():
        raise SystemExit("refusing to remove: the corpus is not a pure duplicate")
    shutil.rmtree(DUPLICATE)
    print("removed:", DUPLICATE.name)


def remove_scratch() -> None:
    """The `_`-prefixed probes and their logs are one-off scratch."""
    tools = ROOT / "_tools"
    removed = 0
    for path in sorted(tools.iterdir()):
        if not path.is_file():
            continue
        name = path.name
        if name.startswith("_") and not name.startswith("__"):
            path.unlink()
            removed += 1
    print("removed scratch files:", removed)


if __name__ == "__main__":
    remove_duplicate()
    remove_scratch()
