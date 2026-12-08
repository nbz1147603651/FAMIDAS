# -*- coding: utf-8 -*-
"""Quantify what a 桥博 V4 model actually contains, to compare with BDN manifest info."""
import json
import os
import sys
from collections import Counter

BASE = sys.argv[1] if len(sys.argv) > 1 else r"D:\WorkDocuments\ZJIC\B.PROJECTS\17.柬埔寨湄公河大桥\20260828校审记录单与图纸改动\20260901金银岛中桥\20260901\构件计算"


def leaf_paths(v, prefix="", out=None, seen=None):
    if out is None:
        out = []
    if seen is None:
        seen = set()
    if isinstance(v, dict):
        for k, vv in v.items():
            leaf_paths(vv, f"{prefix}.{k}" if prefix else k, out, seen)
    elif isinstance(v, list):
        if not v:
            out.append(prefix + "[]")
        else:
            for item in v:
                leaf_paths(item, prefix + "[]", out, seen)
    else:
        out.append(prefix)
    return out


def block_summary(obj):
    lines = []
    for k, v in obj.items():
        if isinstance(v, dict):
            lines.append(f"    {k}: object({len(v)}) -> {', '.join(list(v.keys())[:14])}")
        elif isinstance(v, list):
            head = ""
            if v and isinstance(v[0], dict):
                head = " -> " + ", ".join(list(v[0].keys())[:14])
            lines.append(f"    {k}: array[{len(v)}]{head}")
        else:
            s = repr(v)
            if len(s) > 50:
                s = s[:47] + "..."
            lines.append(f"    {k} = {s}")
    return lines


def dump(path):
    with open(path, "r", encoding="utf-8-sig") as fh:
        data = json.load(fh)
    rel = os.path.basename(path)
    print(f"\n########## {rel}  ({os.path.getsize(path):,} B)")
    ml = data.get("modelList", [])
    print(f"modelList = {len(ml)} 个模型; modelRelations = {len(data.get('modelRelations', []))}")
    for i, m in enumerate(ml):
        print(f"  [{i}] name={m.get('name')!r} calcMode={m.get('calcMode')!r}")
    m0 = ml[0]
    for key in ("bridgeModel", "generalInfo", "materialDefine", "calcInfo", "pierInfo",
                "operation", "geologyInfo", "drillHoleInfo", "knockList", "reportdata"):
        if key in m0:
            print(f"  --- {key} ---")
            print("\n".join(block_summary({key: m0[key]})))
    for key in ("sectionList", "tendons", "steelbars", "constructionList", "stiffeningribs", "earthquakeList"):
        if key in m0:
            arr = m0[key]
            print(f"  --- {key}: {len(arr)} 项 ---")
            if arr and isinstance(arr[0], dict):
                print(f"    [0] keys: {', '.join(arr[0].keys())}")
    # leaf field count
    paths = leaf_paths(data)
    uniq = sorted(set(paths))
    print(f"  >>> 叶子字段路径: {len(paths)} 处 / 去重 {len(uniq)} 条")
    # per top-level block contribution
    c = Counter()
    for p in paths:
        top = p.split(".")[0]
        c[top] += 1
    print("  >>> 叶子字段按顶层块分布: " + ", ".join(f"{k}={v}" for k, v in c.most_common()))
    return len(uniq)


def main():
    targets = []
    for root, _d, names in os.walk(BASE):
        for n in names:
            if n.lower().endswith(".json"):
                targets.append(os.path.join(root, n))
    targets.sort()
    for t in targets:
        if "箱梁1" in t or "薄壁桥台1" in t or "桩柱式桥台2" in t:
            dump(t)


if __name__ == "__main__":
    main()
