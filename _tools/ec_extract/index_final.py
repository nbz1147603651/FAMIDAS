# -*- coding: utf-8 -*-
"""Final clause index + bulk formula reconstruction into per-standard files."""
import os, re, json, collections, fitz
SRC = r"D:\WorkDocuments\ZJIC\A.各国规范\欧标\Eurocodes--老外发"
OUT = r"D:\VScode_mac\FAMIDAS\_tools\ec_extract"
PAGES = os.path.join(OUT,"pages")
FILES = {
 "EN1990": r"Eurocode 0\BS EN 1990 2002.pdf",
 "EN1990_NA": r"Eurocode 0\NA to BS EN 1990 2002.pdf",
 "EN1991-1-1": r"Eurocode 1\BS EN 1991-1-1 2002.pdf",
 "EN1991-1-3": r"Eurocode 1\BS EN 1991-1-3 2003.pdf",
 "EN1991-1-4": r"Eurocode 1\BS EN 1991-1-4 2005.pdf",
 "EN1991-1-5": r"Eurocode 1\BS EN 1991-1-5 2003.pdf",
 "EN1991-2":  r"Eurocode 1\BS EN 1991-2 2003.pdf",
 "EN1991-4":  r"Eurocode 1\BS EN 1991-4 2006.pdf",
 "EN1992-1-1":r"Eurocode 2\BS EN 1992-1-1 2004.pdf",
 "EN1992-1-1_NA": r"Eurocode 2\NA to BS EN 1992-1-1 2004.pdf",
 "EN1992-2":  r"Eurocode 2\BS EN 1992-2 2005.pdf",
 "EN1992-3":  r"Eurocode 2\BS EN 1992-3 2006.pdf",
 "EN1993-1-1":r"Eurocode 3\BS EN 1993-1-1 2005.pdf",
 "EN1997-1":  r"Eurocode 7\BS EN 1997-1 2004.pdf",
}
OFFSET = {"EN1990":2}; DEFAULT_OFFSET=4
# detect body start: first page>12 whose text matches a section-1 heading
BODY_START = {"EN1992-1-1":18,"EN1993-1-1":13}
for key, rel in FILES.items():
    if key in BODY_START: continue
    d = os.path.join(PAGES,key)
    if not os.path.isdir(d): continue
    found=None
    for fn in sorted(os.listdir(d)):
        if not fn.endswith(".txt"): continue
        phys=int(fn[1:-4])
        if phys<13: continue
        txt=open(os.path.join(d,fn),encoding="utf-8").read()
        if re.search(r"^\s*1(\.\d+)*\s+[A-Z][a-z]", txt, re.M):
            found=phys; break
    if found: BODY_START[key]=found
print("BODY_START:", BODY_START)
json.dump(BODY_START, open(os.path.join(OUT,"_bodystart.json"),"w",encoding="utf-8"), indent=1)

CLAUSE = re.compile(r"^\s*(\d{1,2}(?:\.\d{1,2}){0,4}(?:\(\d{1,2}\))?|[A-Z]\d{1,2}(?:\.\d{1,2}){0,4}(?:\(\d{1,2}\))?)\s+([A-Z][^\n]{2,90})")
idx=collections.defaultdict(dict)
for key in sorted(os.listdir(PAGES)):
    d=os.path.join(PAGES,key)
    if not os.path.isdir(d): continue
    off=OFFSET.get(key,DEFAULT_OFFSET); start=BODY_START.get(key,1)
    for fn in sorted(os.listdir(d)):
        if not fn.endswith(".txt"): continue
        phys=int(fn[1:-4])
        if phys<start: continue
        for line in open(os.path.join(d,fn),encoding="utf-8").read().split("\n"):
            line=line.strip()
            mm=CLAUSE.match(line)
            if not mm: continue
            cl=mm.group(1); title=mm.group(2).strip()
            if len(title.split())>14: continue
            if "...." in title or "…" in title: continue
            if cl not in idx[key]:
                idx[key][cl]={"title":title,"pdf_page":phys,"printed":phys-off}
json.dump(idx, open(os.path.join(OUT,"_clause_index.json"),"w",encoding="utf-8"), ensure_ascii=False, indent=1)
for k in sorted(idx): print(f"  {k:16s} clauses={len(idx[k])}")
