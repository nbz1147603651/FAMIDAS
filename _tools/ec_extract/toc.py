# -*- coding: utf-8 -*-
"""Extract TOC entries (clause -> printed page) from front matter of each PDF."""
import fitz, os, re, json
SRC = r"D:\WorkDocuments\ZJIC\A.各国规范\欧标\Eurocodes--老外发"
FILES = {
 "EN1990": r"Eurocode 0\BS EN 1990 2002.pdf",
 "EN1991-2":  r"Eurocode 1\BS EN 1991-2 2003.pdf",
 "EN1991-1-5": r"Eurocode 1\BS EN 1991-1-5 2003.pdf",
 "EN1992-1-1":r"Eurocode 2\BS EN 1992-1-1 2004.pdf",
 "EN1992-2":  r"Eurocode 2\BS EN 1992-2 2005.pdf",
 "EN1992-3":  r"Eurocode 2\BS EN 1992-3 2006.pdf",
 "EN1993-1-1":r"Eurocode 3\BS EN 1993-1-1 2005.pdf",
 "EN1997-1":  r"Eurocode 7\BS EN 1997-1 2004.pdf",
}
TOC = re.compile(r"^\s*(\d{1,2}(?:\.\d{1,2}){0,4}|[A-Z]\d{1,2}(?:\.\d{1,2}){0,4})\s+(.+?)\s*\.{2,}\s*(\d{1,3})\s*$")
TOC2 = re.compile(r"^\s*(\d{1,2}(?:\.\d{1,2}){0,4}|[A-Z]\d{1,2}(?:\.\d{1,2}){0,4})\s+([A-Za-z][^|]{3,70}?)\s{2,}(\d{1,3})\s*$")
res={}
for key, rel in FILES.items():
    doc = fitz.open(os.path.join(SRC, rel)); toc={}
    for i in range(min(20, doc.page_count)):
        txt = doc[i].get_text("text")
        for line in txt.split("\n"):
            line=line.rstrip()
            m = TOC.match(line) or TOC2.match(line)
            if m:
                cl=m.group(1); t=re.sub(r"\s+"," ",m.group(2)).strip(); pg=int(m.group(3))
                if cl not in toc and len(t.split())<=12:
                    toc[cl]={"title":t,"printed":pg}
    doc.close()
    res[key]=toc
    print(f"== {key}: {len(toc)} TOC entries")
json.dump(res, open(r"D:\VScode_mac\FAMIDAS\_tools\ec_extract\_toc.json","w",encoding="utf-8"), ensure_ascii=False, indent=1)
