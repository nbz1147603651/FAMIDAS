# -*- coding: utf-8 -*-
"""Dump the structural skeleton of exported 桥博 V4 JSON files.

Purpose: enumerate exactly which data blocks a V4 analysis model needs, so we can
compare against what the BDN manifest-level parse actually yields.
"""
import json
import os
import sys

BASE = sys.argv[1] if len(sys.argv) > 1 else r"D:\WorkDocuments\ZJIC\B.PROJECTS\17.柬埔寨湄公河大桥\20260828校审记录单与图纸改动\20260901金银岛中桥\20260901\构件计算"


def shape(v, depth=0, maxdepth=3, prefix=""):
    out = []
    pad = "  " * depth
    if isinstance(v, dict):
        for k, vv in v.items():
            if isinstance(vv, dict):
                out.append(f"{pad}{k}: object({len(vv)})")
                if depth < maxdepth:
                    out.extend(shape(vv, depth + 1, maxdepth))
            elif isinstance(vv, list):
                out.append(f"{pad}{k}: array[{len(vv)}]")
                if vv and depth < maxdepth:
                    first = vv[0]
                    if isinstance(first, (dict, list)):
                        out.append(f"{pad}  [0] ->")
                        out.extend(shape(first, depth + 2, maxdepth))
                    else:
                        out.append(f"{pad}  [0] = {first!r}")
            else:
                s = repr(vv)
                if len(s) > 60:
                    s = s[:57] + "..."
                out.append(f"{pad}{k} = {s}")
    return out


def main():
    files = []
    for root, _dirs, names in os.walk(BASE):
        for n in names:
            if n.lower().endswith(".json"):
                files.append(os.path.join(root, n))
    files.sort()
    print(f"found {len(files)} json under {BASE}")
    for f in files:
        rel = os.path.relpath(f, BASE)
        try:
            with open(f, "r", encoding="utf-8-sig") as fh:
                data = json.load(fh)
        except Exception as e:  # noqa: BLE001
            print(f"\n=== {rel} :: LOAD FAIL {e}")
            continue
        size = os.path.getsize(f)
        print(f"\n=== {rel}  ({size:,} B)")
        if isinstance(data, dict):
            print("TOP KEYS: " + ", ".join(data.keys()))
            for line in shape(data, 0, 2):
                print(line)
        else:
            print(f"top type = {type(data).__name__}")


if __name__ == "__main__":
    main()
