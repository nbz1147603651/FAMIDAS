# -*- coding: utf-8 -*-
"""Dump per-page text layers from Eurocode PDFs for clause location. Read-only on sources."""
import fitz, os, re, json, sys

SRC = r"D:\WorkDocuments\ZJIC\A.各国规范\欧标\Eurocodes--老外发"
OUT = r"D:\VScode_mac\FAMIDAS\_tools\ec_extract\pages"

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

WM = re.compile(r"Licensed Copy|Nanyang Tech University Library")

summary = {}
for key, rel in TARGETS:
    path = os.path.join(SRC, rel)
    if not os.path.exists(path):
        summary[key] = {"error": "missing", "path": path}
        continue
    doc = fitz.open(path)
    d = os.path.join(OUT, key)
    os.makedirs(d, exist_ok=True)
    # find roman numeral front matter / offset
    pages = []
    for i, page in enumerate(doc):
        t = page.get_text("text")
        t = WM.sub("", t)
        with open(os.path.join(d, f"p{i+1:04d}.txt"), "w", encoding="utf-8") as f:
            f.write(t)
        pages.append(t)
    summary[key] = {"file": rel, "npages": doc.page_count, "dir": d}
    doc.close()
    print(f"{key:16s} {doc.page_count if False else summary[key]['npages']:4d} pages -> {d}")

with open(os.path.join(OUT, "_summary.json"), "w", encoding="utf-8") as f:
    json.dump(summary, f, ensure_ascii=False, indent=1)
print("DONE")
