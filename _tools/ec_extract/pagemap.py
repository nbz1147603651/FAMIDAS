# -*- coding: utf-8 -*-
"""Derive physical->printed page mapping from footer line of each dumped page."""
import os, re, json
OUT = r"D:\VScode_mac\FAMIDAS\_tools\ec_extract\pages"
res = {}
for key in sorted(os.listdir(OUT)):
    d = os.path.join(OUT, key)
    if not os.path.isdir(d): continue
    mapping = {}
    for fn in sorted(os.listdir(d)):
        if not fn.endswith(".txt"): continue
        phys = int(fn[1:-4])
        lines = [l.strip() for l in open(os.path.join(d, fn), encoding="utf-8").read().split("\n") if l.strip()]
        # footer = last non-empty line that is a number or roman
        cand = None
        for l in reversed(lines[-4:] if len(lines)>=4 else lines):
            if re.fullmatch(r"[-–—\s]*([0-9]{1,4}|[ivxlcdmIVXLCDM]+)[-–—\s]*", l):
                cand = l.strip(); break
        if cand is None and lines:
            # search any line in last 5 that is a bare number
            for l in reversed(lines[-6:]):
                m = re.fullmatch(r"[-–—\s]*([0-9]{1,4})[-–—\s]*", l)
                if m: cand = l.strip(); break
        mapping[phys] = cand
    res[key] = mapping
with open(os.path.join(OUT,"_pagemap.json"),"w",encoding="utf-8") as f:
    json.dump(res,f,ensure_ascii=False,indent=0)
for key in sorted(res):
    m = res[key]
    print("==",key)
    # print compact run: physical -> printed for first 25 and any transitions
    prev=None
    for p in range(1, max(m)+1):
        v=m.get(p)
        if p<=22 or (prev is not None and str(v).replace("-","") != str(prev).replace("-","")) or p>max(m)-4:
            print(f"   phys {p:4d} -> printed {v!r}")
        prev=v
