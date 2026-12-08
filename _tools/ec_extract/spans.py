# -*- coding: utf-8 -*-
import fitz, os, re, sys
SRC = r"D:\WorkDocuments\ZJIC\A.各国规范\欧标\Eurocodes--老外发"
FILES = {
 "EN1990": r"Eurocode 0\BS EN 1990 2002.pdf",
 "EN1991-1-5": r"Eurocode 1\BS EN 1991-1-5 2003.pdf",
 "EN1991-2":  r"Eurocode 1\BS EN 1991-2 2003.pdf",
 "EN1991-4":  r"Eurocode 1\BS EN 1991-4 2006.pdf",
 "EN1992-1-1":r"Eurocode 2\BS EN 1992-1-1 2004.pdf",
 "EN1992-2":  r"Eurocode 2\BS EN 1992-2 2005.pdf",
 "EN1992-3":  r"Eurocode 2\BS EN 1992-3 2006.pdf",
 "EN1993-1-1":r"Eurocode 3\BS EN 1993-1-1 2005.pdf",
 "EN1997-1":  r"Eurocode 7\BS EN 1997-1 2004.pdf",
 "EN1990_NA": r"Eurocode 0\NA to BS EN 1990 2002.pdf",
 "EN1992-1-1_NA": r"Eurocode 2\NA to BS EN 1992-1-1 2004.pdf",
 "EN1991-1-1": r"Eurocode 1\BS EN 1991-1-1 2002.pdf",
 "EN1991-1-3": r"Eurocode 1\BS EN 1991-1-3 2003.pdf",
 "EN1991-1-4": r"Eurocode 1\BS EN 1991-1-4 2005.pdf",
}
WM = re.compile(r"Licensed Copy|Nanyang Tech University Library")
key=sys.argv[1]; phys=int(sys.argv[2])
doc=fitz.open(os.path.join(SRC,FILES[key])); page=doc[phys-1]
d=page.get_text("dict")
for bi,b in enumerate(d["blocks"]):
    if b.get("type")!=0: continue
    for li,l in enumerate(b["lines"]):
        parts=[]
        for s in l["spans"]:
            t=WM.sub("",s["text"]).strip()
            if t: parts.append(f"<{s['size']:.1f}>{t}")
        if parts:
            print(f"blk{bi:02d} ln{li:02d} dir={l['dir']} y={l['bbox'][1]:7.1f} x0={l['bbox'][0]:6.1f} :: "+" | ".join(parts))
doc.close()
