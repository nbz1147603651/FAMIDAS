# -*- coding: utf-8 -*-
"""Reliable physical->printed page map using bottom-most text block coordinates."""
import fitz, os, re, json
SRC = r"D:\WorkDocuments\ZJIC\A.各国规范\欧标\Eurocodes--老外发"
OUT = r"D:\VScode_mac\FAMIDAS\_tools\ec_extract"
TARGETS = [
    ("EN1990",   r"Eurocode 0\BS EN 1990 2002.pdf"),
    ("EN1990_NA",r"Eurocode 0\NA to BS EN 1990 2002.pdf"),
    ("EN1991-1-1", r"Eurocode 1\BS EN 1991-1-1 2002.pdf"),
    ("EN1991-1-3", r"Eurocode 1\BS EN 1991-1-3 2003.pdf"),
    ("EN1991-1-4", r"Eurocode 1\BS EN 1991-1-4 2005.pdf"),
    ("EN1991-1-5", r"Eurocode 1\BS EN 1991-1-5 2003.pdf"),
    ("EN1991-2",  r"Eurocode 1\BS EN 1991-2 2003.pdf"),
    ("EN1991-4",  r"Eurocode 1\BS EN 1991-4 2006.pdf"),
    ("EN1992-1-1",r"Eurocode 2\BS EN 1992-1-1 2004.pdf"),
    ("EN1992-1-1_NA", r"Eurocode 2\NA to BS EN 1992-1-1 2004.pdf"),
    ("EN1992-2",  r"Eurocode 2\BS EN 1992-2 2005.pdf"),
    ("EN1992-3",  r"Eurocode 2\BS EN 1992-3 2006.pdf"),
    ("EN1993-1-1",r"Eurocode 3\BS EN 1993-1-1 2005.pdf"),
    ("EN1997-1",  r"Eurocode 7\BS EN 1997-1 2004.pdf"),
]
NUM = re.compile(r"^[\s\u2013\u2014\-–]*([0-9]{1,4}|[ivxlcdmIVXLCDM]{1,9})[\s\u2013\u2014\-–]*$")
WM = re.compile(r"Licensed Copy|Nanyang Tech University Library")
allmap = {}
for key, rel in TARGETS:
    doc = fitz.open(os.path.join(SRC, rel))
    m = {}
    for i, page in enumerate(doc):
        ph = page.rect.height
        best = None
        for b in page.get_text("blocks"):
            x0,y0,x1,y1,txt = b[0],b[1],b[2],b[3],b[4]
            t = WM.sub("", txt).strip()
            if not t: continue
            mm = NUM.fullmatch(t)
            if not mm: continue
            if y0 > ph*0.80:   # bottom region = footer
                if best is None or y0 > best[0]:
                    best = (y0, mm.group(1))
        m[i+1] = best[1] if best else None
    allmap[key] = m
    # infer offset: mode of (phys - printed) for pages where printed is arabic int
    from collections import Counter
    diffs = []
    for p,v in m.items():
        if v and v.isdigit():
            diffs.append(p - int(v))
    off = Counter(diffs).most_common(3)
    print(f"{key:16s} n={doc.page_count:4d} offsets(phys-printed)={off}  first_numeric_phys={min([p for p,v in m.items() if v and v.isdigit()] or [0])}")
    doc.close()
with open(os.path.join(OUT,"_pagemap.json"),"w",encoding="utf-8") as f:
    json.dump(allmap,f,ensure_ascii=False,indent=0)
print("SAVED")
