# -*- coding: utf-8 -*-
"""Reconstruct formulas from PDF spans using font-size (sub/superscript) and geometry."""
import fitz, os, sys, re, json
SRC = r"D:\WorkDocuments\ZJIC\A.各国规范\欧标\Eurocodes--老外发"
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
WM = re.compile(r"Licensed Copy|Nanyang Tech University Library")

def spans_of(key, phys):
    doc = fitz.open(os.path.join(SRC, FILES[key]))
    page = doc[phys-1]
    d = page.get_text("dict")
    out = []
    for b in d["blocks"]:
        if b.get("type") != 0: continue
        for l in b["lines"]:
            for s in l["spans"]:
                t = WM.sub("", s["text"]).strip()
                if not t: continue
                out.append({"text":t,"size":round(s["size"],2),
                            "bbox":[round(v,1) for v in s["bbox"]],
                            "flags":s["flags"],"font":s["font"],"dir":l["dir"]})
    doc.close()
    return out

def lines_of(key, phys, ytol=2.0):
    """Group spans into visual lines; sort by x; mark sub/superscript by size+vertical offset."""
    sp = spans_of(key, phys)
    if not sp: return []
    # baseline approx: use bbox bottom for normal, but for raised/lowered use span bbox
    rows = {}
    for s in sp:
        # cluster by vertical center
        placed = False
        for yk in list(rows):
            if abs(yk - s["bbox"][1]) <= ytol:
                rows[yk].append(s); placed=True; break
        if not placed:
            rows[s["bbox"][1]] = [s]
    res=[]
    for yk in sorted(rows):
        items = sorted(rows[yk], key=lambda s: s["bbox"][0])
        base = max(i["size"] for i in items)
        parts=[]
        for i in items:
            t=i["text"]
            if i["size"] < base-0.3:
                # sub or super: compare bbox bottom vs row baseline (max bottom of base-size spans)
                pass
            parts.append((i,t))
        res.append((round(yk,1), items))
    return res

def render_lines(key, phys, filt=None):
    sp = spans_of(key, phys)
    # group into rows by bbox top proximity
    rows={}
    for s in sp:
        placed=False
        for yk in list(rows):
            if abs(yk-s["bbox"][1])<=2.0:
                rows[yk].append(s); placed=True; break
        if not placed: rows[s["bbox"][1]]=[s]
    out=[]
    for yk in sorted(rows):
        items=sorted(rows[yk], key=lambda s:s["bbox"][0])
        base=max(i["size"] for i in items)
        base_bot=max((i["bbox"][3] for i in items if i["size"]>=base-0.3), default=None)
        txt=[]
        for i in items:
            t=i["text"]
            if i["size"] < base-0.3 and base_bot is not None:
                if i["bbox"][3] < base_bot-0.5: t="^{"+t+"}"
                elif i["bbox"][3] > base_bot+0.5: t="_{"+t+"}"
            txt.append(t)
        line=" ".join(txt)
        if filt is None or filt in line:
            out.append((yk, line, [ (round(i['bbox'][0]),round(i['bbox'][1]),round(i['bbox'][2]),round(i['bbox'][3]),i['size'],i['text']) for i in items]))
    return out

if __name__=="__main__":
    a=sys.argv[1:]
    key=a[0]; phys=int(a[1]); filt=a[2] if len(a)>2 and a[2]!="-" else None
    for yk,line,items in render_lines(key,phys,filt):
        print(f"[{yk:7.1f}] {line}")
