#!/usr/bin/env python3
"""Check coverage gaps: md files on disk vs rows in unified inventory."""
import json
import os
import csv
from collections import Counter

FAM = r"D:\VScode_mac\FAMIDAS"
OUT = os.path.join(FAM, "MIDAS知识总纲")
rows = json.load(open(os.path.join(OUT, "_all_rows.json"), encoding="utf-8"))

CHECK = [
    ("civilnx", os.path.join(FAM, "midas-help", "CivilNX")),
    ("civildesigner", os.path.join(FAM, "midas-help", "CivilDesigner")),
    ("gsd", os.path.join(FAM, "midas-help", "GSD")),
    ("pbim", os.path.join(FAM, "midas-help", "PBIM")),
    ("pdf", os.path.join(FAM, "midas-help", "PDF")),
    ("api", os.path.join(FAM, "midas-api", "pages")),
]

for cid, root in CHECK:
    disk = set()
    for dp, dn, fn in os.walk(root):
        for f in fn:
            if f.endswith(".md"):
                disk.add(os.path.relpath(os.path.join(dp, f), root).replace("\\", "/"))
    listed = set()
    for r in rows:
        if r["corpus"] != cid:
            continue
        m = r.get("md") or ""
        # api 语料的 md 形如 pages/xxx.md，磁盘侧是相对 pages/ 目录
        if cid == "api":
            m = m.split("/")[-1]
        listed.add(m)
    extra = disk - listed
    print("=== %s: disk=%d listed=%d  未列入=%d" % (cid, len(disk), len(listed), len(extra)))
    for x in sorted(extra)[:12]:
        print("      ", x)
    print()
