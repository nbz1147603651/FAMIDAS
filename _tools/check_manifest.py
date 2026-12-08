#!/usr/bin/env python3
"""Check manifest.json structure: does it include orphan pages not in topics.csv?"""
import json
import os

FAM = r"D:\VScode_mac\FAMIDAS"
for name in ["CivilNX", "CivilDesigner", "GSD", "PBIM"]:
    p = os.path.join(FAM, "midas-help", name, "manifest.json")
    d = json.load(open(p, encoding="utf-8"))
    print("=" * 60)
    print(name, "top keys:", list(d.keys()))
    for k, v in d.items():
        if isinstance(v, list):
            print("   %s: list[%d]" % (k, len(v)))
            if v:
                print("      sample:", json.dumps(v[0], ensure_ascii=False)[:300])
        elif isinstance(v, dict):
            print("   %s: dict keys=%s" % (k, list(v.keys())[:8]))
        else:
            print("   %s: %s" % (k, str(v)[:80]))
