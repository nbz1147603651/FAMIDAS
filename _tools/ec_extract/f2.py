# -*- coding: utf-8 -*-
"""Block-level formula reconstructor: sorts spans by x within a block, detects
sub/superscript via font size + vertical offset vs baseline."""
import fitz, os, re, sys, statistics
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

def page_lines(key, phys):
    """Return list of visual rows: (y, [spans]) grouped across blocks by baseline."""
    doc = fitz.open(os.path.join(SRC, FILES[key])); page = doc[phys-1]
    d = page.get_text("dict"); raw=[]
    for b in d["blocks"]:
        if b.get("type")!=0: continue
        for l in b["lines"]:
            for s in l["spans"]:
                t = WM.sub("", s["text"])
                if not t.strip(): continue
                raw.append({"t":s["text"],"size":round(s["size"],2),
                            "x0":s["bbox"][0],"y0":s["bbox"][1],"y1":s["bbox"][3],
                            "x1":s["bbox"][2],"blk":b["number"] if "number" in b else 0})
    doc.close()
    # group by baseline row: use y0 clustering tolerant to sub/superscript (size-based)
    rows=[]
    for s in sorted(raw, key=lambda s:(round(s["y0"],1), s["x0"])):
        best=None
        for r in rows:
            if abs(r["y"]-s["y0"])<=1.6:
                best=r; break
        if best is None:
            rows.append({"y":s["y0"],"spans":[s]})
        else:
            best["spans"].append(s)
            # update row anchor to weighted mean of base-size spans
            base=max(x["size"] for x in best["spans"])
            bs=[x for x in best["spans"] if x["size"]>=base-0.3]
            best["y"]=sum(x["y0"] for x in bs)/len(bs)
    out=[]
    for r in sorted(rows,key=lambda r:r["y"]):
        items=sorted(r["spans"],key=lambda s:s["x0"])
        base=max(i["size"] for i in items)
        bs=[i for i in items if i["size"]>=base-0.3]
        if not bs: bs=items
        yref=max(i["y1"] for i in bs)
        parts=[]
        for i in items:
            t=i["t"]
            if i["size"] < base-0.3:
                if i["y1"] > yref+0.8: t="_"+t
                elif i["y1"] < yref-0.8: t="^"+t
            parts.append(t)
        out.append((round(r["y"],1), "".join(parts), items))
    return out

if __name__=="__main__":
    key=sys.argv[1]; phys=int(sys.argv[2])
    filt=sys.argv[3] if len(sys.argv)>3 else None
    for y,line,items in page_lines(key,phys):
        if filt and filt not in line: continue
        print(f"[{y:7.1f}] {line}")
