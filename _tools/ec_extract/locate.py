# -*- coding: utf-8 -*-
"""Locate clause headings across dumped pages -> clause/page index."""
import os, re, json, collections
PAGES = r"D:\VScode_mac\FAMIDAS\_tools\ec_extract\pages"
OFFSET = {"EN1990":2}
DEFAULT_OFFSET = 4
CLAUSE = re.compile(r"^\s*(\d{1,2}(?:\.\d{1,2}){0,4}(?:\(\d{1,2}\))?|[A-Z]\d{1,2}(?:\.\d{1,2}){0,4}(?:\(\d{1,2}\))?)\s+([A-Z][^\n]{2,90})")
idx = collections.defaultdict(dict)
for key in sorted(os.listdir(PAGES)):
    d = os.path.join(PAGES, key)
    if not os.path.isdir(d): continue
    off = OFFSET.get(key, DEFAULT_OFFSET)
    for fn in sorted(os.listdir(d)):
        if not fn.endswith(".txt"): continue
        phys = int(fn[1:-4])
        txt = open(os.path.join(d, fn), encoding="utf-8").read()
        for line in txt.split("\n"):
            line = line.strip()
            m = CLAUSE.match(line)
            if not m: continue
            cl = m.group(1); title = m.group(2).strip()
            if len(title.split())>14: continue
            k = cl
            if k not in idx[key]:
                idx[key][k] = {"title":title,"pdf_page":phys,"printed":phys-off}
with open(r"D:\VScode_mac\FAMIDAS\_tools\ec_extract\_clause_index.json","w",encoding="utf-8") as f:
    json.dump(idx,f,ensure_ascii=False,indent=1)
for key in ["EN1990","EN1991-2","EN1991-4","EN1991-1-5","EN1992-1-1","EN1992-2","EN1992-3","EN1993-1-1","EN1997-1"]:
    print("=====", key, len(idx[key]), "clauses")
